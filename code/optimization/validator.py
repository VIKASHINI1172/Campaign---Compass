"""Validate serialized rollout plans against a fresh analysis of cutoff evidence."""
from collections import Counter
from decimal import Decimal as D, ROUND_DOWN, InvalidOperation

from evaluation.score_samples import FIELDS, ALLOC, MET, LEFT, REF, parse, pair
from intelligence.analysis import analyze

CENT = D("0.01")


def terms(b, m):
    """Bound expected units by the observed outcomes per dollar. Never treat units as dollars."""
    cap = m["ceiling_usd"]
    if m["remaining_capacity"] is not None and m["qualifying_outcomes"]:
        cap = min(cap, m["remaining_capacity"] * m["spend_usd"] / m["qualifying_outcomes"])
    limits = [l for l in b["limits"] if l["source_id"] in m["source_ids"]]
    fixed = any(l["reason"].startswith(("Signed indivisible booking", "Signed account finance terms for this full"))
                for l in limits)
    return cap.quantize(CENT, rounding=ROUND_DOWN), m["ad_cap_usd"] if fixed else None


def display_metrics(m):
    result = {k: m[k] for k in ("ad_variant_id", "scope", "spend_usd", "qualifying_outcomes")}
    for k in ("primary", "secondary"):
        metric = dict(m[k])
        v = metric["value"]
        if isinstance(v, D):
            metric["value"] = round(v, 2)
        result[k] = metric
    return result


def validate(row, b):
    if not isinstance(row, dict) or tuple(row) != FIELDS:
        return ["wrong columns"]
    try:
        p = parse(row)
    except (ValueError, KeyError, TypeError, InvalidOperation, RecursionError) as exc:
        return [f"schema: {exc}"]
    errors = []
    req = b["request"]
    if p["case_id"] != req["case_id"]:
        errors.append("wrong case")
    budget = D(req["budget_usd"])
    if p[LEFT] + sum(a["allocation_usd"] for a in p[ALLOC]) != budget:
        errors.append("budget identity")
    if any(v != round(v, 2) for v in [p[LEFT], *(a["allocation_usd"] for a in p[ALLOC])]):
        errors.append("fractional cents")
    known = {r["source_id"] for g in b.values() for r in (g if isinstance(g, list) else [g])}
    cited = {r["source_id"] for r in p[REF]}
    if cited - known or req["case_id"] not in cited:
        errors.append("unknown or missing source")
    opportunities = {pair(m): m for m in analyze(b)}
    reported = {pair(m): m for m in p[MET]}
    for k, m in reported.items():
        if k not in opportunities:
            errors.append(f"unknown metric placement {k}")
        elif m != display_metrics(opportunities[k]):
            errors.append(f"incorrect metrics {k}")
    totals = Counter()
    for a in p[ALLOC]:
        k = pair(a)
        m = opportunities.get(k)
        if not m or not m["eligible"] or m["classification"] != "scale":
            errors.append(f"unknown or ineligible placement {k}")
            continue
        if k not in reported or not set(m["source_ids"]) <= cited:
            errors.append(f"missing support {k}")
        sec = m["secondary"]
        if (m["primary"]["status"] != "confirmed" or sec["status"] != "confirmed"
                or sec["meets_limit"] is not True):
            errors.append(f"unsettled or failed {k}")
        amount = a["allocation_usd"]
        cap, price = terms(b, m)
        if amount > cap:
            errors.append(f"ad, scope or capacity cap {k}")
        if price is not None and (amount != price or len(p[ALLOC]) != 1):
            errors.append("indivisible or exclusive booking")
        totals[k[1]] += amount
        if m["scope_cap_usd"] is not None and totals[k[1]] > D(str(m["scope_cap_usd"])):
            errors.append(f"shared scope cap {k[1]}")
    return errors
