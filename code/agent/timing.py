"""Parse signed test-slot terms only when the recorded format is recognized."""
import re
from datetime import date, timedelta
from decimal import Decimal as D


def schedule(note, req, balance):
    if "day zero" not in note:
        return {}
    days = re.search(r"allow two (?:more )?days after delivery", note, re.I)
    start = re.search(r"(?:begins |slot is |Start )(\d{4}-\d\d-\d\d|[A-Z][a-z]+ \d+)", note)
    deadline = re.search(r"by ([A-Z][a-z]+ \d+)", req["question"])
    if not (days and start and deadline):
        return {}

    def calendar(s):
        if "-" in s:
            return date.fromisoformat(s)
        month, day = s.split()
        months = "January February March April May June July August September October November December".split()
        return date(int(req["as_of"][:4]), months.index(month)+1, int(day))

    first, last = calendar(start[1]), calendar(deadline[1])

    def slot(label, cost, n, available, daily):
        delivery = (n + daily - 1) // daily
        settled = first + timedelta(days=delivery + 2)
        return dict(slot=label, estimated_cost_usd=cost, available_for_test_usd=balance,
                    fits_budget=balance >= cost, fits_deadline=settled <= last,
                    fits_inventory=n <= available, required_per_arm=n, available_per_arm=available,
                    daily_per_arm=daily, delivery_days=delivery, review_days=2,
                    starts_on=str(first), result_on=str(settled), deadline=str(last),
                    feasible=balance >= cost and n <= available and settled <= last,
                    shortfall_usd=max(0, cost-balance), surplus_usd=max(0, balance-cost))

    if "Accelerated costs" in note:
        alternatives = []
        for label in ("Standard", "Accelerated"):
            part = note.split(label + " costs ")[1].split(".")[0]
            cost, n, x, y = map(int, re.findall(r"\d+", part))
            available, daily = (x, y) if label == "Standard" else (y, x)
            alternatives.append(slot(label, cost, n, available, daily))
        best = max(alternatives, key=lambda a: (a["feasible"], a["required_per_arm"]))
        return dict(best, alternatives=alternatives, recommended_slot=best["slot"] if best["feasible"] else None)
    media = re.search(r"\$(\d+) (?:for each|per) arm", note)
    fee = re.search(r"setup is \$(\d+) once", note)
    size = re.search(r"(?:takes|must book) (\d+).*?with (\d+) available.*?(\d+) (?:assigned )?per arm", note)
    if not (media and size and (fee or "no setup charge" in note)):
        return {}
    fixed = D(fee[1]) if fee else D(0)
    return dict(slot("signed", 2*D(media[1])+fixed, *map(int, size.groups())),
                media_per_arm_usd=D(media[1]), one_time_fee_usd=fixed)
