"""Historical metrics. Keep unrounded Decimal values until presentation."""
import re
from decimal import Decimal as D
from math import sqrt


def ratio(n, d, scale=1):
    if n is None or not d:
        return None
    return D(str(n)) * scale / D(str(d))


def performance(spend, impressions, clicks, outcomes, returns=None, reviewed=None, revenue=None):
    return dict(ctr_pct=ratio(clicks, impressions, 100), cpc_usd=ratio(spend, clicks),
                conversion_rate_pct=ratio(outcomes, clicks, 100),
                cost_per_outcome=ratio(spend, outcomes),
                return_rate_pct=ratio(returns, reviewed, 100), roas=ratio(revenue, spend))


def wilson(successes, n):
    """95% Wilson interval in percentage points for an observed proportion."""
    if not n or successes is None or not 0 <= successes <= n:
        return None
    z = 1.959963984540054
    p = successes / n
    mid = p + z*z/(2*n)
    half = z * sqrt((p*(1-p) + z*z/(4*n))/n)
    return (max(0, 100*(mid-half)/(1+z*z/n)), min(100, 100*(mid+half)/(1+z*z/n)))


def contribution(req, ad, limits):
    """Return a signed unit value after incentive, or None for unresolved terms."""
    values = set()
    for row in limits:
        for amount in re.findall(r"Contribution is \$([\d.]+) per qualifying", row["reason"]):
            values.add(D(amount))
    text = req["question"]
    for day, terms in re.findall(
            r"signed contribution terms published and effective on (\d{4}-\d\d-\d\d) are ([^.]+(?:\.\d+[^.]*)*)",
            text, re.I):
        if day <= req["as_of"]:
            for amount, target in re.findall(r"\$(\d+(?:\.\d+)?) (?:per qualifying unit )?for (ad_\d+)", terms):
                if target == ad:
                    values.add(D(amount))
    if not values and req["outcome_value_usd"]:
        values.add(D(req["outcome_value_usd"]))
    if len(values) == 1:
        return values.pop() - D(req["incentive_cost_usd"] or "0")
    return None


def primary(req, ad, limits, spend, count, status):
    objective = req["objective"]
    value = None
    unit = "count" if objective == "max_confirmed_outcomes" else "USD"
    details = {}
    if count is not None:
        if objective == "cost_per_outcome":
            value = ratio(spend, count)
        elif objective == "max_confirmed_outcomes":
            value = count
        elif objective == "net_value":
            rate = contribution(req, ad, limits)
            if rate is not None:
                details["unit_after_incentive_usd"] = rate
                value = count * rate - spend
                details["net_per_dollar"] = ratio(value, spend)
                if "project whole qualifying outcomes" in req["question"].lower():
                    prices = {D(str(l["max_spend_usd"])) for l in limits
                              if "Contribution is" in l["reason"] and l["max_spend_usd"] is not None}
                    if len(prices) == 1 and spend > 0:
                        price = prices.pop()
                        projected = int((price * count) // spend)
                        details["forecast"] = dict(status="projected", price_usd=price,
                                                   outcomes=projected, net_value=projected * rate - price)
        else:
            raise ValueError(objective)
    if value is None and status == "confirmed":
        status = "unavailable"
    return dict(name=objective, value=value, unit=unit, status=status), details


def protected(req, n, d, status):
    limit, op = D(req["secondary_limit_pct"]), req["secondary_operator"]
    value = ratio(n, d, 100)
    if value is None and status == "confirmed":
        status = "unavailable"
    passed = None
    if status == "confirmed":
        passed = {"<=": 100*n <= limit*d, ">=": 100*n >= limit*d}[op]
    return dict(name=req["secondary_metric"], value=value, unit="percent", status=status,
                numerator=n, denominator=d, operator=op, limit=limit, meets_limit=passed)
