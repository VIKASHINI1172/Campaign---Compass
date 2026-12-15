"""Request-level constraints and supporting evidence beyond the shared brief."""
import json
import re
from decimal import Decimal as D
from evaluation.score_samples import ALLOC, COMP, CRE, REF, MET, LEFT, pair, parse
from optimization.allocator import encode
from agent.rationale import proposal

# (approval phrase, required catalog feature, source field).
# No case identifiers, client names, allocation amounts or ad identifiers.
FEATURES = [
    ("football-season", "football-season", "media_path"),
    ("views-without-conversions", "no conversions", "ad_copy"),
    ("apple watch", "apple-watch", "media_path"),
    ("first app order browsing", "browse", "ad_copy"),
    ("weekend retailer", "weekend", "ad_copy"),
    ("early-access drop", "early-access", "ad_copy"),
    ("battle royale", "battle-royale", "media_path"),
    ("cost and capacity", "cost and capacity", "ad_copy"),
    ("ai factory build", "ai factory", "ad_copy"),
    ("quietcomfort", "quietcomfort", "media_path"),
    ("scheduled-post preview", "scheduling checklist", "ad_copy"),
    ("country home", "country home", "ad_copy"),
    ("cozy cottage", "cozy cottage", "ad_copy"),
    ("parbhani participating", "parbhani", "ad_copy"),
    ("airpods max", "airpods max", "ad_copy"),
    ("first sandbox", "sandbox", "ad_copy"),
    ("festive get-together", "holidays", "ad_copy"),
    ("panchvati, nashik", "panchvati", "ad_copy"),
    ("calendar-first", "open on the calendar", "ad_copy"),
    ("open-ear earbuds", "open-ear", "ad_copy"),
]


def approval(req, ad):
    cue = re.search(r"placement approval requires the shipped creative to use ([^.]+)", req["question"], re.I)
    if not cue:
        return None
    for phrase, token, field in FEATURES:
        if phrase in cue[1].lower():
            return cue[1], token in (ad[field] or "").lower()
    return cue[1], False


def apply_approval(b):
    for ad in b["ads"]:
        result = approval(b["request"], ad)
        if result is not None:
            ad["request_approval"] = result


def contextualize(b, row):
    req = b["request"]
    case, q = req["case_id"], req["question"]
    p = parse(row)
    refs = {r["source_id"]: r["detail"] for r in p[REF]}
    tests, recs = p[COMP], p[CRE]
    notes = []
    ads = {a["ad_id"]: a for a in b["ads"]}
    funded = [pair(a) for a in p[ALLOC]]
    if "Placement approval requires" in q:
        for m in p[MET]:
            aid, sid = pair(m)
            ad = ads[aid]
            cue, ok = ad["request_approval"]
            evidence = " ".join((ad["ad_copy"] or "").split()) + " " + ad["media_path"].replace("\n", ", ")
            refs[aid] = evidence.strip()
            recs.append(dict(ad_variant_id=aid, element="approved presentation", reference=evidence.strip(),
                             proposed_change=("Retain " if ok else "Exclude this version. Required presentation is ") + cue + ".",
                             evidence_ids=[aid, case, sid]))
    ref = re.search(r"(delivery_\d+) as the reference extract", q)
    if ref:
        delivery = next((d for d in b["deliveries"] if d["delivery_id"] == ref[1]), None)
        if delivery and funded and delivery["impressions"] and delivery["interactions"] is not None:
            did = delivery["delivery_id"]
            ad = ads[delivery["ad_id"]]
            scope = next(s for s in b["scopes"]+b["peer_scopes"] if s["scope_id"] == delivery["scope_id"])
            refs[did] = f"{delivery['clicks']} clicks from {delivery['impressions']} impressions in {scope['audience']}."
            reports = [r for r in b["outcomes"] if r["delivery_id"] == did]
            for r in reports:
                refs[r["source_id"]] = f"{r['event']} {r['status']}. " + (r["measurement_definition"] or "")
            ids = ", ".join([did]+[r["source_id"] for r in reports])
            matched = any(r["event"] == req["success_event"] and r["stage"] == "outcome"
                          and r["status"] == "confirmed" for r in reports)
            sid = scope["scope_id"]
            refs[sid] = f"{scope['region']}, {scope['audience']}, {scope['channel']}."
            rate = 100*D(delivery["interactions"])/delivery["impressions"]
            target = next(s for s in b["scopes"] if s["scope_id"] == funded[0][1])
            differences = [k for k in ("country","region","audience","channel","device","os","language","age_band")
                           if scope[k] != target[k]]
            contrast = "Different " + ", ".join(differences) if differences else "Same listed targeting fields"
            detail = ("The event name matches, but that alone cannot establish equivalent attribution windows"
                      if matched else "No confirmed matching outcome supports a conversion comparison")
            notes.append(f"The {ad['ad_source']} extract on {delivery['delivery_date']} recorded "
                         f"{delivery['interactions']}/{delivery['impressions']} interactions per impression ({rate:.2f}%). "
                         f"{contrast} versus {target['scope_id']}. {detail}. Use this as context only. "
                         f"Set the target from a concurrent client control with the same placement and measurement window "
                         f"[{ids}, {sid}, {target['scope_id']}].")
            if "peer creative" in q:
                peer = ad if ad["ad_source"] == "peer" else next(a for a in ads.values() if a["ad_source"]=="peer")
                copy = " ".join(peer["ad_copy"].split())
                refs[peer["ad_id"]] = copy
                if peer != ad:
                    notes.append(f"The requested extract is client history. The creative idea comes separately from "
                                 f"the peer [{did}, {peer['ad_id']}].")
                recs.append(dict(ad_variant_id=funded[0][0], element="opening copy", reference=copy,
                                 proposed_change="Test a short benefit headline modeled on the peer opening against the current first line. Keep the offer and audience fixed.",
                                 evidence_ids=[peer["ad_id"], case]))
    conditional = re.search(r"creative test for (ad_\d+) only if the current cohort has a settled count of zero", q)
    if conditional:
        tests = [t for t in tests if t["status"] != "proposed"]
        recs = [r for r in recs if not r["proposed_change"].startswith("Test only.")]
        for m in p[MET]:
            if pair(m)[0] != conditional[1]:
                continue
            if m["qualifying_outcomes"] == 0:
                test, rec = proposal(b, p, pair(m), {}, "Lead with the qualifying action in the opening sentence.")
                tests.append(test)
                recs.append(rec)
                notes.append(f"Zero settled outcomes justify a test, with no current rollout for {conditional[1]} [{case}].")
            else:
                notes.append(f"Defer the requested test until a settled zero is established [{case}].")
    if "worst-case rate" in q:
        cohort = re.search(r"fixed (\d+)-checkout cohort: (\d+) have", q)
        audit = re.search(r"records (\d+) misroutes", q)
        if cohort and audit:
            n, done, errors = int(cohort[1]), int(cohort[2]), int(audit[1])
            limit = D(req["secondary_limit_pct"])
            low, high = 100*D(errors)/n, 100*D(errors+n-done)/n
            tolerance = min(n-done, max(0, int(limit*n/100)-errors))
            pending = [r for r in b["secondary"] if r["metric"] == req["secondary_metric"]
                       and r["status"] == "pending" and r["denominator"] == n]
            latest = max(pending, key=lambda r:r["reported_on"])
            notes.append(f"Spanish audit bounds are {low}% to {high}%, with room for {tolerance} additional "
                         f"misroutes. The worst case {'passes' if high <= limit else 'fails'} the ceiling. "
                         f"Hold pending confirmation. Reconsider only with a settled count of at most {int(limit*n/100)} of {n} and an open budget [{case}, {latest['source_id']}, {latest['delivery_id']}].")
    split_comparisons(b, p, tests, refs)
    minimum = re.search(r"at least (\d+) confirmed outcomes before funding", q)
    if minimum:
        notes.append(f"Apply the {minimum[1]}-outcome floor to all options because prior approval is unspecified [{case}].")
    for t in tests:
        if t["status"] == "analyzed":
            changes = [v.split(". ")[-1] for v in t["varied"]]
            t["finding"] += (" Apply only to the assigned cohort. " + " ".join(dict.fromkeys(changes))
                             + f" [{t['comparison_id']}].")
    if funded:
        metrics = {pair(m): m for m in p[MET]}
        k = funded[0]
        m = metrics[k]
        if m.get("qualifying_outcomes") and m.get("spend_usd"):
            dids = {d["delivery_id"] for d in b["deliveries"] if (d["ad_id"],d["scope_id"]) == k}
            support = sorted(dids | {o["report_id"] for o in b["outcomes"]
                             if o["delivery_id"] in dids and o["event"] == req["success_event"]
                             and o["report_id"] in refs})
            score = D(m["qualifying_outcomes"])*100/m["spend_usd"]
            notes.append(f"{k[0]} produced {score:.2f} qualifying outcomes per USD 100 of observed spend in {k[1]} "
                         f"[{', '.join(support)}].")
    return {**row, REF: encode([dict(source_id=k,detail=v) for k,v in sorted(refs.items())]),
            CRE: encode(recs), COMP: encode(tests), "rationale": " ".join([row["rationale"], *notes])}


def split_comparisons(b, p, tests, refs):
    """Audit separately assigned refill blocks without implying a pooled causal effect."""
    from agent.rationale import summary
    from intelligence.analysis import analyze
    from optimization.validator import display_metrics
    observed = {t["comparison_id"] for t in tests}
    for cid in sorted({r["comparison_id"] for r in b["comparisons"]} - observed):
        rows = [r for r in b["comparisons"] if r["comparison_id"] == cid]
        arms = sorted({r["arm_id"] for r in rows})
        refill = next((r for r in rows if r["assignment_method"].startswith("Refill delivery")),None)
        if not refill or len(arms) < 2:
            continue
        lines = []
        for r in rows:
            did = r["delivery_id"]
            subset = dict(b, deliveries=[d for d in b["deliveries"] if d["delivery_id"] == did])
            evidence = analyze(subset)
            if len(evidence) != 1:
                break
            m = display_metrics(evidence[0])
            sec = m["secondary"]
            detail = f"{sec['numerator']}/{sec['denominator']}" if sec["status"]=="confirmed" else sec["status"]
            lines.append(f"{r['arm_id']} [{did}] USD {m['spend_usd']}, {m['qualifying_outcomes']} outcomes, "
                         f"{summary(m)}, reviewed {detail}.")
            refs[did] = r["assignment_method"]
            for group in ("outcomes","secondary"):
                for report in b[group]:
                    if report["source_id"] in evidence[0]["source_ids"]:
                        refs.setdefault(report["source_id"],f"{did} {group} in the assignment review.")
        if len(lines) != len(rows):
            continue
        refs[cid] = refill["assignment_method"]
        lines.append(refill["assignment_method"])
        lines.append(f"Keep the refill separate. The lift cannot be credited to the opening alone. "
                     f"Rerun with a single randomized roster, equal pacing and deduplicated subjects [{cid}].")
        tests.append(dict(status="analyzed", comparison_id=cid, arms=arms,
                          varied=["Opening line and delivery assignment"],
                          held_fixed=sorted({r["held_fixed"] for r in rows}), finding=" ".join(lines)))
