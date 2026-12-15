"""Generate sample predictions using requests and cutoff evidence only."""
import csv
import json
import sys
from collections import Counter
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data.retrieval import DATA, build_case_evidence
from evaluation.score_samples import FIELDS, pair
from intelligence.analysis import analyze
from optimization.validator import terms, validate, display_metrics


def rank(m, price):
    objective = m["primary"]["name"]
    count, spend = m["qualifying_outcomes"], m["spend_usd"]
    if objective == "net_value":
        forecast = m["diagnostics"].get("forecast")
        score = forecast["net_value"] if forecast else m["diagnostics"]["net_per_dollar"]
    elif objective == "max_confirmed_outcomes":
        score = (price * count) // spend if price else D(count) / spend
    elif objective == "cost_per_outcome":
        score = -m["primary"]["value"]
    else:
        raise ValueError(objective)
    return -score, pair(m)


def greedy(b, rows):
    remaining = D(b["request"]["budget_usd"])
    used = Counter()
    allocations = []
    candidates = [(m, *terms(b, m)) for m in rows if m["eligible"]]
    exclusive = any(price is not None for _, _, price in candidates)
    for m, cap, price in sorted(candidates, key=lambda item: rank(item[0], item[2])):
        ad, sid = pair(m)
        room = remaining
        if m["scope_cap_usd"] is not None:
            room = min(room, D(str(m["scope_cap_usd"])) - used[sid])
        amount = min(room, cap)
        if exclusive and (price is None or amount < price):
            continue
        if price is not None:
            amount = price
        if amount <= 0:
            continue
        allocations.append(dict(ad_variant_id=ad, scope={"scope_id": sid}, allocation_usd=amount))
        remaining -= amount
        used[sid] += amount
        if not remaining or exclusive:
            break
    return allocations


def encode(value):
    # The public fields are counts and amounts rounded to at most two decimals.
    def numeric(x):
        if isinstance(x, D):
            return int(x) if x == int(x) else float(x)
        raise TypeError(type(x))
    return json.dumps(value, default=numeric, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def citations(b, rows, shown, scopes):
    req = b["request"]
    question = req["question"].lower()
    sources = {req["case_id"]: f"Budget USD {req['budget_usd']}, objective {req['objective']}, "
               f"{req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%."}
    selected = {ref for m in shown for ref in m["source_ids"]}
    for r in b["scopes"]:
        if r["scope_id"] in selected:
            sources[r["scope_id"]] = f"{r['region'] or r['country']}, {r['audience']}, {r['channel']}."
    for r in b["limits"]:
        if r["source_id"] in selected:
            sources[r["source_id"]] = r["reason"]
    for r in b["outcomes"]:
        if r["source_id"] in selected:
            sources[r["source_id"]] = f"{r['delivery_id']} {r['event']} {r['status']}" + (
                f", count {r['count']}." if r["count"] is not None else ".")
    for r in b["secondary"]:
        if r["source_id"] in selected:
            sources[r["source_id"]] = f"{r['delivery_id']} {r['metric']} {r['status']}" + (
                f", {r['numerator']} of {r['denominator']}." if r["numerator"] is not None else ".")
    # Retain the strongest excluded cohort per scope when the buyer asks about it.
    if any(word in question for word in ("archive", "audience can be booked", "historic", "overseas")):
        for scope in b["scopes"]:
            if scope["eligible"]:
                continue
            group = [m for m in rows if pair(m)[1] == scope["scope_id"] and m["qualifying_outcomes"]]
            if group:
                leader = max(group, key=lambda m: m["qualifying_outcomes"])
                selected.update(leader["source_ids"])
                sources[scope["scope_id"]] = f"Excluded audience in {scope['region'] or scope['country']}."
                for r in b["outcomes"]:
                    if r["source_id"] in leader["source_ids"]:
                        sources[r["source_id"]] = f"Excluded cohort, {r['event']} {r['count']}."
    for r in b["ads"]:
        if r["ad_id"] in selected:
            sources[r["ad_id"]] = f"{r['brand']} campaign creative."
        elif "peer" in question and r["ad_source"] == "peer" and r["brand"].lower() in question:
            selected.add(r["ad_id"])
            sources[r["ad_id"]] = f"{r['brand']} peer creative. Excluded from rollout."
    linked = set()
    for r in b["deliveries"]:
        if r["delivery_id"] in selected or (r["ad_id"] in selected and r["scope_id"] in
                                            {s["scope_id"] for s in b["peer_scopes"]}):
            sources[r["delivery_id"]] = f"{r['ad_id']} in {r['scope_id']} spent USD {r['spend_usd']}."
            if r["scope_id"] in scopes:
                linked.add(r["delivery_id"])
    for r in b["comparisons"]:
        if r["delivery_id"] in linked:
            sources[r["source_id"]] = "Recorded comparison assignment for the placement."
    if any(word in question for word in ("timestamp", "opening", "playback")):
        for r in b["segments"]:
            if r["delivery_id"] in linked:
                sources[r["source_id"]] = (f"{r['delivery_id']} from {r['segment_start_ms']} "
                                           f"to {r['segment_end_ms']} ms.")
    return [dict(source_id=k, detail=v) for k, v in sorted(sources.items())]


def render(b, rows, allocations, fallback=False):
    req = b["request"]
    left = D(req["budget_usd"]) - sum(a["allocation_usd"] for a in allocations)
    scopes = {r["scope_id"] for r in b["scopes"] if r["eligible"]}
    shown = [m for m in rows if pair(m)[1] in scopes]
    refs = citations(b, rows, shown, scopes)
    if fallback:
        text = "Validation failed twice. Hold the entire budget."
    elif allocations:
        text = "Fund confirmed placements within the secondary limit and booking caps."
    else:
        text = "Hold rollout spending. No supported booking fits the available budget."
    text += f" Remaining USD {left:.2f} [{req['case_id']}]."
    return dict(zip(FIELDS, (req["case_id"], encode(allocations), format(left, ".2f"),
                             encode([display_metrics(m) for m in shown]), "[]", "[]", encode(refs), text)))


def plan(b, candidate=None):
    """On failure discard the proposal, rebuild from source, then fail closed."""
    rows = analyze(b)
    if candidate is None:
        candidate = render(b, rows, greedy(b, rows))
    errors = validate(candidate, b)
    if not errors:
        return candidate, "valid"
    restored = analyze(b)
    retry = render(b, restored, greedy(b, restored))
    if not validate(retry, b):
        return retry, "repaired"
    hold = render(b, [], [], fallback=True)
    failures = validate(hold, b)
    if failures:
        raise ValueError(f"Invalid fallback: {failures}")
    return hold, "hold"


def main():
    with (DATA / "sample_marketing_requests.csv").open(encoding="utf-8-sig", newline="") as stream:
        cases = [r["case_id"] for r in csv.DictReader(stream)]
    if len(set(cases)) != len(cases) or len(cases) != 37:
        raise ValueError("unexpected sample IDs")
    results = [plan(build_case_evidence(case)) for case in cases]
    path = DATA.parent / "sample_predictions.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(row for row, _ in results)
    print(path.name, dict(Counter(state for _, state in results)))


if __name__ == "__main__":
    main()
