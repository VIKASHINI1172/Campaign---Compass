"""Scope-level screening only. No budget assignment or sample output lookup."""
import re
from collections import defaultdict
from decimal import Decimal as D

from data.retrieval import build_case_evidence, validate_cutoff
from .metrics import performance, primary, protected, wilson


def snapshot(rows, fields):
    """Keep one observation per delivery. Reject competing settled snapshots."""
    if not rows:
        return None, "unavailable"
    latest = max(rows, key=lambda r: r["reported_on"])
    distinct = {tuple(r[f] for f in fields) for r in rows if r["status"] == "confirmed"}
    definition = (latest.get("measurement_definition") or "").lower()
    if len(distinct) > 1 and not any(s in definition for s in
                                      ("replacing the cumulative snapshot", "after reconciliation", "final attributed outcome for the randomized placement pilot")):
        return None, "unavailable"
    return latest, latest["status"]


def collect(rows, ids, fields):
    grouped = defaultdict(list)
    for row in rows:
        if row["delivery_id"] in ids:
            grouped[row["delivery_id"]].append(row)
    selected = [snapshot(grouped[i], fields) for i in sorted(ids)]
    states = {status for _, status in selected}
    if len(fields) > 1 and len({r["window_days"] for r, _ in selected if r}) > 1:
        states.add("unavailable")
    for status in ("unavailable", "pending", "partial_window"):
        if status in states:
            return [None] * len(fields), status
    return [sum(r[f] for r, _ in selected) for f in fields], "confirmed"


def screen(b, ad, scope, deliveries):
    req = b["request"]
    aid, sid = ad["ad_id"], scope["scope_id"]
    ids = {d["delivery_id"] for d in deliveries}
    dates = {row["delivery_id"]: row["delivery_date"] for row in deliveries}
    limits = [r for r in b["limits"] if (r["ad_id"], r["scope_id"]) == (aid, sid)]
    # A revised clearance replaces the preliminary one for the same constraint.
    current = []
    for field in ("max_spend_usd", "remaining_capacity"):
        candidates = [l for l in limits if l[field] is not None]
        if candidates:
            def stamp(l):
                return l["effective_on"], l["reported_on"]
            newest = max(map(stamp, candidates))
            current.extend(l for l in candidates if stamp(l) == newest and l not in current)
    limits = current
    observed = [r for r in b["outcomes"] if r["delivery_id"] in ids
                and r["reported_on"] >= dates[r["delivery_id"]]
                and r["stage"] == "outcome" and r["event"] == req["success_event"]]
    reviews = [r for r in b["secondary"] if r["delivery_id"] in ids
               and r["reported_on"] >= dates[r["delivery_id"]]
               and r["metric"] == req["secondary_metric"]]
    (count,), os = collect(observed, ids, ["count"])
    (n, d), ss = collect(reviews, ids, ["numerator", "denominator"])
    spend = sum(D(str(row["spend_usd"])) for row in deliveries)
    p, details = primary(req, aid, limits, spend, count, os)
    s = protected(req, n, d, ss)
    clicks = sum(row["clicks"] for row in deliveries)
    impressions = sum(row["impressions"] for row in deliveries)
    returns = (n, d) if s["name"].endswith("return_rate") else (None, None)
    stats = performance(spend, impressions, clicks, count, *returns)
    stats.update(details)
    stats["secondary_ci95_pct"] = wilson(n, d)
    stats["ctr_ci95_pct"] = wilson(clicks, impressions)
    reasons = []
    if scope["eligible"] != 1 or scope["case_id"] != req["case_id"] or not all(
            scope[k] for k in ("country", "audience", "platform", "channel")):
        reasons.append("ineligible market, audience or placement")
    if "request_approval" in ad and not ad["request_approval"][1]:
        reasons.append("request-specific creative approval failed")
    if ad["ad_source"] != "campaign" or ad["campaign_id"] != req["campaign_id"]:
        reasons.append("outside client campaign")
    if not (ad["ad_copy"] or ad["media_path"] or ad["cta"]):
        reasons.append("missing creative")
    handoffs = [l for l in limits if l["reason"].startswith("Signed trafficking handoff")]
    for l in handoffs:
        copy = ad["ad_copy"] or ""
        telugu = bool(re.search(r"[\u0c00-\u0c7f]", copy))
        if "Telugu body copy" in l["reason"]:
            if not telugu:
                reasons.append("Telugu copy required")
        elif "English body copy" in l["reason"]:
            if telugu or not re.search("[a-zA-Z]", copy):
                reasons.append("English copy required")
        else:
            reasons.append("signed creative requirement needs media verification")
    review = ad.get("creative_reviews", {}).get(sid)
    if review and review["required"]:
        if review["passed"]:
            if "signed creative requirement needs media verification" in reasons:
                reasons.remove("signed creative requirement needs media verification")
        else:
            reasons.append("creative does not meet verified placement requirements")
    if "zero live-mode misroutes" in req["question"].lower():
        audits = [r for r in b["secondary"] if r["delivery_id"] in ids
                  and r["reported_on"] >= dates[r["delivery_id"]]
                  and r["metric"] == "live_mode_misrouting_rate"]
        (misroutes, _), audit_status = collect(audits, ids, ["numerator", "denominator"])
        if audit_status != "confirmed" or misroutes != 0:
            reasons.append("separate routing audit failed or missing")
        reviews.extend(audits)
    budget = D(req["budget_usd"])
    scope_cap = scope["max_spend_usd"]
    ad_cap = min((D(str(l["max_spend_usd"])) for l in limits
                  if l["max_spend_usd"] is not None), default=None)
    capacity = min((l["remaining_capacity"] for l in limits
                    if l["remaining_capacity"] is not None), default=None)
    ceiling = min(D(str(v)) for v in (budget, scope_cap, ad_cap) if v is not None)
    if ad_cap == 0:
        reasons.extend(l["reason"] for l in limits if l["max_spend_usd"] == 0)
    if ceiling <= 0 or capacity == 0:
        reasons.append("closed budget, cap or capacity")
    if p["status"] != "confirmed" or not count or spend <= 0:
        reasons.append("insufficient qualifying evidence")
    if s["meets_limit"] is not True:
        reasons.append("secondary failed or unsettled")
    if p["name"] == "net_value" and p["value"] is not None:
        if details.get("forecast", {}).get("net_value", p["value"]) <= 0:
            reasons.append("nonpositive net value")
    minimum = re.search(r"at least (\d+) confirmed outcomes before funding", req["question"], re.I)
    below = minimum and count is not None and count < int(minimum[1])
    if below:
        reasons.append("below requested evidence minimum")
    decision = "hold" if reasons else "scale"
    if (below and len(reasons) == 1) or (
            budget == 0 and "future test" in req["question"].lower()
            and reasons == ["closed budget, cap or capacity"] and ad_cap != 0 and capacity != 0):
        decision = "test"
    return dict(ad_variant_id=aid, scope={"scope_id": sid}, spend_usd=spend,
                qualifying_outcomes=count, primary=p, secondary=s, diagnostics=stats,
                classification=decision, eligible=decision == "scale", reasons=reasons,
                scope_cap_usd=scope_cap, ad_cap_usd=ad_cap, remaining_capacity=capacity,
                ceiling_usd=ceiling, source_ids=sorted({req["case_id"], aid, sid, *ids,
                    *(r["source_id"] for r in observed + reviews + limits)}))


def analyze(bundle):
    validate_cutoff(bundle)
    ads = {a["ad_id"]: a for a in bundle["ads"]}
    scopes = {s["scope_id"]: s for s in bundle["scopes"]}
    groups = defaultdict(dict)
    for row in bundle["deliveries"]:
        if row["scope_id"] in scopes:
            groups[row["ad_id"], row["scope_id"]][row["delivery_id"]] = row
    return [screen(bundle, ads[a], scopes[s], list(rows.values()))
            for (a, s), rows in sorted(groups.items())]


def analyze_case(case_id):
    return analyze(build_case_evidence(case_id))

CREATIVE_REVIEW_ENABLED = True
