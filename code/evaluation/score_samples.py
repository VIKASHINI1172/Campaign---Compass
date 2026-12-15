"""Local sample diagnostics. No official score or learned weights."""
import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal as D, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data.retrieval import DATA, build_case_evidence

FIELDS = ("case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
          "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale")
ID, ALLOC, LEFT, MET, CRE, COMP, REF, WHY = FIELDS
STATUSES = {"confirmed", "pending", "partial_window", "unavailable", "projected"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def string(x):
    return isinstance(x, str) and bool(x.strip())


def number(x):
    require(isinstance(x, D) and x.is_finite() and abs(x.adjusted()) < 100, "invalid number")
    return x


def pair(x):
    a, s = x["ad_variant_id"], x["scope"]["scope_id"]
    require(string(a) and string(s), "invalid placement")
    return a, s


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def reject(token):
    raise ValueError(f"invalid JSON number {token}")


def parse(row):
    require(None not in row and all(string(row[k]) for k in FIELDS), "blank or extra cell")
    p = dict(row)
    p[LEFT] = number(D(row[LEFT]))
    require(p[LEFT] >= 0, "negative remainder")
    for key in (ALLOC, MET, CRE, COMP, REF):
        p[key] = json.loads(row[key], parse_float=D, parse_int=D, parse_constant=reject,
                            object_pairs_hook=unique)
        require(isinstance(p[key], list) and all(isinstance(x, dict) for x in p[key]),
                f"{key} must be an array of objects")
    for key in (ALLOC, MET):
        require(len({pair(x) for x in p[key]}) == len(p[key]), f"duplicate placement in {key}")
    for x in p[ALLOC]:
        require(number(x["allocation_usd"]) > 0, "nonpositive allocation")
    for x in p[MET]:
        m = x["secondary"]
        for metric in (x["primary"], m):
            require(string(metric["name"]) and string(metric["unit"]) and metric["status"] in STATUSES,
                    "metric schema")
            if metric["value"] is not None:
                number(metric["value"])
            else:
                require(metric["status"] != "confirmed", "confirmed null")
        require(m["operator"] in ("<=", ">=") and type(m["meets_limit"]) in (bool, type(None)),
                "secondary schema")
        number(m["limit"])
    for x in p[CRE]:
        require((x["ad_variant_id"] is None or string(x["ad_variant_id"]))
                and string(x["element"]) and string(x["proposed_change"]), "creative schema")
    for x in p[COMP]:
        for key in ("arms", "varied", "held_fixed"):
            require(isinstance(x[key], list) and x[key] and all(map(string, x[key])), key)
        require(len(set(x["arms"])) >= 2, "missing comparison arm")
        if x["status"] == "analyzed":
            require(string(x["comparison_id"]) and string(x["finding"]), "comparison finding")
        else:
            require(x["status"] == "proposed" and x["comparison_id"] is None
                    and string(x["decision_rule"]), "test design")
        for k in ("estimated_cost_usd", "available_for_test_usd"):
            if k in x:
                require(number(x[k]) >= 0, k)
        for k in ("fits_budget", "fits_deadline"):
            if k in x:
                require(type(x[k]) is bool, k)
    for x in p[REF]:
        require(string(x["source_id"]) and string(x["detail"]), "citation schema")
    return p


def money(p):
    return {pair(x): x["allocation_usd"] for x in p[ALLOC]}


def refs(p):
    return {r["source_id"] for r in p[REF]}


def constraints(p, b):
    req = b["request"]
    errors = []
    known = {r["source_id"] for v in b.values() for r in (v if isinstance(v, list) else [v])}
    cited = refs(p)
    if not cited or cited - known:
        errors.append("missing or unknown citations " + str(sorted(cited - known)))
    ads = {r["ad_id"]: r["ad_source"] for r in b["ads"]}
    scopes = {r["scope_id"]: r for r in b["scopes"]}
    placements = defaultdict(set)
    for d in b["deliveries"]:
        placements[d["ad_id"], d["scope_id"]].add(d["delivery_id"])
    for x in p[CRE]:
        if x["ad_variant_id"] is not None and x["ad_variant_id"] not in ads:
            errors.append("unknown creative")
    for x in p[COMP]:
        if x["status"] == "analyzed":
            arms = {r["arm_id"] for r in b["comparisons"] if r["comparison_id"] == x["comparison_id"]}
            if arms != set(x["arms"]):
                errors.append("comparison arms")
        elif any(k in x for k in ("fits_budget", "estimated_cost_usd", "available_for_test_usd")):
            cost = x.get("estimated_cost_usd")
            if (cost is None or x.get("available_for_test_usd") != p[LEFT]
                    or x.get("fits_budget") is not (cost <= p[LEFT])):
                errors.append("test budget")
    amounts = money(p)
    metrics = {pair(x): x for x in p[MET]}
    totals = Counter()
    for (a, s), amount in amounts.items():
        totals[s] += amount
        if ads.get(a) != "campaign" or not scopes.get(s, {}).get("eligible"):
            errors.append(f"ineligible {a}/{s}")
        if (a, s) not in metrics:
            errors.append(f"missing metrics {a}/{s}")
        for l in b["limits"]:
            if (a, s) == (l["ad_id"], l["scope_id"]):
                cap = l["max_spend_usd"]
                if l["remaining_capacity"] == 0 or (cap is not None and amount > D(str(cap))):
                    errors.append(f"ad cap {a}/{s}")
    for s, total in totals.items():
        cap = scopes.get(s, {}).get("max_spend_usd")
        if cap is not None and total > D(str(cap)):
            errors.append(f"scope cap {s}")
    for key, m in metrics.items():
        ids = placements[key]
        primary, sec = m["primary"], m["secondary"]
        limit, op = D(req["secondary_limit_pct"]), req["secondary_operator"]
        if (not ids or primary["name"] != req["objective"] or sec["name"] != req["secondary_metric"]
                or sec["operator"] != op or sec["limit"] != limit):
            errors.append(f"request mismatch {key}")
        passed = None
        if sec["status"] == "confirmed":
            passed = sec["value"] <= limit if op == "<=" else sec["value"] >= limit
        if sec["meets_limit"] is not passed:
            errors.append(f"incorrect limit flag {key}")
        for metric, group, column, target in (
                (primary, "outcomes", "event", req["success_event"]),
                (sec, "secondary", "metric", req["secondary_metric"])):
            observed = {r["status"] for r in b[group] if r["delivery_id"] in ids
                        and r[column] == target and r.get("stage", "outcome") == "outcome"}
            if metric["status"] != "projected" and metric["status"] not in (observed or {"unavailable"}):
                errors.append(f"unsupported {group} status {key}")
        if key not in amounts:
            continue
        if not passed or primary["status"] != "confirmed":
            errors.append(f"unsupported funding {key}")
        supported = set()
        for i in ids:
            outcomes = [r for r in b["outcomes"] if r["delivery_id"] == i and r["stage"] == "outcome"
                        and r["event"] == req["success_event"] and r["status"] == "confirmed"]
            secondary = [r for r in b["secondary"] if r["delivery_id"] == i
                         and r["metric"] == req["secondary_metric"] and r["status"] == "confirmed"]
            for r in secondary:
                lhs, rhs = 100 * r["numerator"], limit * r["denominator"]
                compliant = lhs <= rhs if op == "<=" else lhs >= rhs
                if compliant:
                    if r["report_id"] in cited and any(o["count"] and o["report_id"] in cited for o in outcomes):
                        supported.add(i)
        if not supported:
            errors.append(f"no cited passing report pair {key}")
    return errors


def freeze(value):
    """Preserve inner array order, distinct booleans, and numeric equivalence."""
    if isinstance(value, dict):
        return tuple(sorted((k, freeze(v)) for k, v in value.items()))
    if isinstance(value, list):
        return ("list", tuple(map(freeze, value)))
    return (type(value), value)


def compare(p, gold):
    actual, expected = money(p), money(gold)
    diff = []
    for k in FIELDS:
        if k == ALLOC:
            equal = actual == expected
        elif k in (MET, CRE, COMP, REF):
            def normalized(plan):
                return Counter(freeze(x) for x in plan[k])
            equal = normalized(p) == normalized(gold)
        else:
            equal = p[k] == gold[k]
        if not equal:
            diff.append(k)
    return diff


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        require(tuple(reader.fieldnames or ()) == FIELDS, "expected exact eight-column header")
        rows = defaultdict(list)
        for row in reader:
            rows[row[ID]].append(row)
        return rows


def run(path):
    gold = read(DATA / "sample_output.csv")
    rows = read(path)
    extras = rows.keys() - gold.keys()
    if extras:
        print("Unexpected cases:", sorted(map(str, extras)))
    valid = matches = overlap = proposed = expected = 0
    counts = Counter()
    print("case_id   schema budget constraints funded held refs(hit/given/gold) differing fields")
    for case, reference in gold.items():
        g = parse(reference[0])
        expected += len(refs(g))
        try:
            require(len(rows[case]) == 1, "missing" if not rows[case] else "duplicate")
            p = parse(rows[case][0])
        except (ValueError, TypeError, KeyError, InvalidOperation, RecursionError) as e:
            print(f"{case:<10}FAIL   -      -           -      -    -  {e}")
            continue
        b = build_case_evidence(case)
        budget = sum(money(p).values()) + p[LEFT] == D(b["request"]["budget_usd"])
        errors = constraints(p, b)
        diff = compare(p, g)
        counts.update(set(FIELDS) - set(diff))
        funded = money(p).keys() == money(g).keys()
        def held(plan):
            return {pair(x) for x in plan[MET]} - money(plan).keys()
        same_hold = held(p) == held(g)
        hit = len(refs(p) & refs(g))
        overlap += hit
        proposed += len(refs(p))
        valid += int(budget and not errors)
        matches += int(not diff)
        flags = ["PASS" if ok else "FAIL" for ok in (budget, not errors, funded, same_hold)]
        print(f"{case:<10}PASS   {flags[0]:7}{flags[1]:12}{flags[2]:7}{flags[3]:5}"
              f"{hit}/{len(refs(p))}/{len(refs(g))}  {', '.join(diff) or '-'}")
        for reason in errors:
            print("  ", reason)
    print("Field matches:", " ".join(f"{k}={counts[k]}" for k in FIELDS))
    print(f"Valid {valid}/{len(gold)} | All fields match {matches}/{len(gold)} | "
          f"Citation overlap {overlap}, given {proposed}, expected {expected}")
    return int(bool(extras) or valid != len(gold))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", nargs="?", type=Path, help="CSV of sample predictions")
    parser.add_argument("--self-check", action="store_true", help="validate worked examples only")
    args = parser.parse_args()
    path = args.candidate or DATA.parent / "sample_predictions.csv"
    if args.self_check:
        if args.candidate:
            parser.error("choose a candidate or --self-check")
        path = DATA / "sample_output.csv"
    if not args.self_check and not args.candidate and not path.exists():
        parser.error("No sample_predictions.csv yet. To check the worked examples, run "
                     "python3 code/evaluation/score_samples.py --self-check")
    if path.resolve() == (DATA / "sample_output.csv").resolve():
        print("REFERENCE SELF-CHECK ONLY. No predictions evaluated.")
    try:
        sys.exit(run(path))
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
