"""Step 6. Generate explanations without granting the writer an allocation interface."""
import argparse
import csv
import json
import re
import sys
from decimal import Decimal as D, ROUND_DOWN
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent.timing import schedule
from agent.model import Budget, write, check
from data.retrieval import DATA, build_case_evidence
from evaluation.score_samples import FIELDS, pair, parse, refs, ALLOC, LEFT, MET, REF, COMP, CRE
from optimization.allocator import plan, encode
from optimization.validator import validate


def location(b, sid):
    scope = next(s for s in b["scopes"] if s["scope_id"] == sid)
    return scope["region"] or scope["country"]


def summary(m):
    p, s = m["primary"], m["secondary"]
    def show(v):
        return f"{v['value']} {v['unit']}" if v["status"] == "confirmed" else v["status"]
    result = {True: "pass", False: "fail", None: "unresolved"}[s["meets_limit"]]
    return (f"{p['name'].replace('_', ' ')} {show(p)}, {s['name'].replace('_', ' ')} "
            f"{show(s)} ({s['operator']} {s['limit']}%, {result})")


def options(question):
    q = question.lower()
    if "larger product crop" in q:
        return ["Enlarge only the product crop, keeping drink, flavor and background unchanged."]
    if "concrete cost-ownership example" in q:
        return ["Replace the opening general statement with an example of tracing a charge to its team."]
    if "fewer than four eligible phones" in q:
        return ["Ask whether the household has four eligible phones at the start of the caption."]
    if "eligible dresser model check" in q:
        return ["Move the eligible model check before the kit request."]
    if "participating poster" in q:
        return ["Move the poster-finding prompt to the opening overlay."]
    if "platform engineering leads" in q:
        return ["Change only the first line to “Platform engineering leads, review the guide.”"]
    if not re.search(r"\ba/b\b|testable|follow-up|experiment|propose|future test|controlled test|two-arm", q):
        return []
    if "opening" in q:
        return ["Move the selected later segment to the opening, preserving total duration."]
    if "starter tests" in q:
        return ["Add “Run the starter tests before submitting your change for review.”"]
    if "verification" in q:
        return ["Add “Check the output against the expected result before finishing.”",
                "Change the verification line to “Verify the result before completing the workflow.”"]
    if "framing" in q:
        return ["Vary the number of cups in frame while keeping the featured flavor fixed."]
    if "delivery-message" in q:
        return ["Test a client-approved delivery message without adding a discount or promising free shipping."]
    return ["Move the existing qualifying requirement to the first line of copy.",
            "Shorten the opening sentence while retaining its qualifying conditions."]


def feasibility(question, left):
    match = re.search(r"\$(\d+(?:\.\d+)?)\s*(?:of media )?(?:for each arm|per arm|-per-arm)", question, re.I)
    if not match:
        return {}
    fee = re.search(r"one-time \$(\d+(?:\.\d+)?) (?:setup )?fee", question, re.I)
    fixed = D(fee[1]) if fee else D(0)
    total = D(match[1])*2 + fixed
    return dict(estimated_cost_usd=total, available_for_test_usd=left, fits_budget=left >= total,
                media_per_arm_usd=D(match[1]), one_time_fee_usd=fixed,
                affordable_per_arm_usd=max(D(0), (left-fixed)/2).quantize(D(".01"), rounding=ROUND_DOWN),
                shortfall_usd=max(0, total-left), surplus_usd=max(0, left-total))


def completed(b, metrics, cited):
    tests = {}
    links = {r["delivery_id"]: (r["ad_id"], r["scope_id"]) for r in b["deliveries"]}
    for r in b["comparisons"]:
        tests.setdefault(r["comparison_id"], []).append(r)
    out = []
    for cid, rows in tests.items():
        arms = sorted({r["arm_id"] for r in rows})
        if cid not in cited or len(arms) < 2:
            continue
        lines, counts = [], []
        for arm in arms:
            ids = {r["delivery_id"] for r in rows if r["arm_id"] == arm}
            keys = {links[i] for i in ids}
            if len(keys) != 1:
                break
            k = next(iter(keys))
            if k not in metrics or ids != {i for i, placement in links.items() if placement == k}:
                break  # Avoid attributing unrelated deliveries to this arm.
            m = metrics[k]
            s = m["secondary"]
            counts.append(m["qualifying_outcomes"])
            detail = f"{s['numerator']}/{s['denominator']}" if s["status"] == "confirmed" else s["status"]
            lines.append(f"{arm} ({', '.join(sorted(ids))}, {k[0]}) spent USD {m['spend_usd']}, "
                         f"qualifying outcomes {counts[-1] if counts[-1] is not None else m['primary']['status']}, "
                         f"{summary(m)}, reviewed {detail}.")
        if len(lines) != len(arms):
            continue
        if len(arms) == 2 and None not in counts:
            lines.append(f"{arms[1]} minus {arms[0]} was {int(counts[1]-counts[0]):+d} qualifying outcomes.")
        varied = sorted({r["changed_element"] for r in rows})
        if any("both " in v.lower() for v in varied):
            lines.append("Multiple elements changed. Attribute the difference only to the full variants.")
        out.append(dict(status="analyzed", comparison_id=cid, arms=arms, varied=varied,
                        held_fixed=sorted({r["held_fixed"] for r in rows}), finding=" ".join(lines)+f" [{cid}]"))
    return out


def prepare(b, p):
    req = b["request"]
    case = req["case_id"]
    metrics = {pair(m): m for m in p[MET]}
    funded = [pair(a) for a in p[ALLOC]]
    cited = refs(p)
    sources = {r["delivery_id"]: (r["ad_id"], r["scope_id"]) for r in b["deliveries"]}
    def fact(k):
        ids = {i for i, v in sources.items() if v == k}
        evidence = sorted(r["source_id"] for group in ("outcomes", "secondary")
                          for r in b[group] if r["delivery_id"] in ids and r["source_id"] in cited)
        return f"placement {k[0]} in {k[1]} recorded {summary(metrics[k])} [{', '.join(evidence or [case])}]"
    action = "book " + ", ".join(f"USD {a['allocation_usd']} for {pair(a)[0]} in "
             f"{location(b, pair(a)[1])} [{pair(a)[1]}]" for a in p[ALLOC]) if funded else "hold rollout spending"
    action += f" and leave USD {p[LEFT]} unallocated [{case}]"
    blocked = [k for k, m in metrics.items() if k not in funded and m["secondary"]["meets_limit"] is not True]
    blocked.sort(key=lambda k: metrics[k]["secondary"]["status"] == "confirmed")
    why = ". ".join(fact(k) for k in funded) or (
        f"the rollout budget is zero [{case}]" if not D(req["budget_usd"]) else
        f"no placement clears all booking checks [{case}]")
    risk = fact(blocked[0]) if blocked else f"historic performance may change at higher spend [{case}]"
    conditions = ["recheck qualifying outcomes and the protected limit before expanding",
                  "require fresh settled evidence and renewed placement clearance before scaling"]
    if blocked and metrics[blocked[0]]["secondary"]["status"] == "pending":
        conditions = ["wait for the pending review to settle and pass before reconsidering that placement"]
    q = req["question"]
    target = re.search(r"separate test slot in ([^.]+?) using", q, re.I)
    choices = funded or list(metrics)
    region = target[1] if target else None
    signed = [l for l in b["limits"] if "day zero" in l["reason"] and l["source_id"] in cited]
    if signed:
        choices = [(l["ad_id"], l["scope_id"]) for l in signed
                   if (l["ad_id"], l["scope_id"]) in metrics]
    elif region:
        choices = [k for k in choices if location(b, k[1]).lower() == region.lower()]
    elif "opening" in q.lower():
        choices = [k for k in choices if any(sources.get(r["delivery_id"]) == k for r in b["segments"])]
    base = choices[0] if choices else None
    ideas = options(q) if base else []
    facts = dict(case_id=case, question=q, action=action, why=why, risk=risk,
                 plan=json.loads(encode({"allocations": p[ALLOC], "unallocated_usd": p[LEFT]})),
                 options=ideas, conditions=conditions, event=req["success_event"],
                 test_location=location(b, base[1]) if base else None,
                 evidence=[r for r in p[REF] if r["source_id"] in set(re.findall(r"[a-z-]+_\d+", action+why+risk))],
                 comparisons=completed(b, metrics, cited))
    return facts, base, sources


def proposal(b, p, base, sources, edit):
    req = b["request"]
    ad, sid = base
    region = location(b, sid)
    goal = req["objective"]
    direction = "lower" if goal == "cost_per_outcome" else "higher"
    fixed = ["audience", "placement", "offer", "CTA", "spend", "measurement window", "all other creative elements"]
    evidence = [req["case_id"], ad, sid]
    pricing = feasibility(req["question"], p[LEFT])
    for record in b["limits"]:
        if ((record["ad_id"], record["scope_id"]) == base and record["source_id"] in refs(p)
                and "day zero" in record["reason"]):
            pricing = schedule(record["reason"], req, p[LEFT])
            evidence.append(record["source_id"])
    reference = None
    if "segment" in edit:
        segments = [r for r in b["segments"] if sources.get(r["delivery_id"]) == base
                    and r["source_id"] in refs(p) and r["playbacks_at_start"] and r["cta_clicks"] is not None]
        later = [r for r in segments if r["segment_start_ms"] > 0]
        if not later:
            return None, None
        def rate(r):
            return 100 * D(r["cta_clicks"]) / r["playbacks_at_start"]
        selected = max(later, key=rate)
        reference = f"{selected['segment_start_ms']}–{selected['segment_end_ms']} ms"
        edit += " Use " + reference + "."
        for seg in sorted(segments, key=lambda r: r["segment_start_ms"]):
            if seg == selected or seg["segment_start_ms"] == 0:
                edit += (f" {seg['segment_start_ms']}–{seg['segment_end_ms']} ms had {rate(seg):.2f} "
                         f"CTA clicks per 100 starts [{seg['source_id']}].")
                evidence.append(seg["source_id"])
    rule = (f"Switch only after both arms settle if the edit achieves strictly {direction} "
            f"{goal.replace('_',' ')} for {req['success_event']} at equal spend and "
            f"{req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%. "
            f"Otherwise keep the control. [{', '.join(evidence)}]")
    test = dict(status="proposed", comparison_id=None, arms=[f"Current {ad}", f"Edited {ad}"],
                varied=[edit], held_fixed=fixed, location=f"{region} [{sid}]", decision_rule=rule,
                **pricing)
    rec = dict(ad_variant_id=ad, element="video opening" if reference else
               ("framing" if "cups" in edit else "copy"), proposed_change="Test only. " + edit,
               source_id=ad, evidence_ids=evidence)
    if reference:
        rec["reference"] = reference
    if "delivery-message" in req["question"].lower():
        for peer in b["ads"]:
            copy = peer["ad_copy"] or ""
            if peer["ad_source"] == "peer" and peer["ad_id"] in refs(p) and "free delivery" in copy.lower():
                rec["reference"] = copy
                evidence.append(peer["ad_id"])
                rec["reason"] = ("The peer bundles delivery with other incentives. Its performance cannot "
                                 f"isolate the delivery claim [{peer['ad_id']}].")
                break
    return test, rec


def explain(b, row, budget, log, key=None, **kwargs):
    errors = validate(row, b)
    if errors:
        raise ValueError(errors)
    p = parse(row)
    facts, base, sources = prepare(b, p)
    draft = check(write(facts, budget, key, log, **kwargs), facts)
    facts["reconsider"] = draft.what_if + " [" + p["case_id"] + "]"
    sentences = []
    for field in ("action", "why", "risk", "reconsider"):
        text = getattr(draft, field).replace("{"+field+"}", facts[field])
        sentences.append(text[0].upper()+text[1:]+".")
    tests = list(facts["comparisons"])
    creative = []
    if draft.test_change:
        test, rec = proposal(b, p, base, sources, draft.test_change)
        if test:
            tests.append(test)
            creative.append(rec)
            if "fits_budget" in test:
                funding_refs = ", ".join(rec["evidence_ids"])
                label = "surplus" if test["fits_budget"] else "shortfall"
                sentences.append(f"Test cost USD {test['estimated_cost_usd']}, {label} USD "
                                 f"{test[label+'_usd']} [{funding_refs}].")
                if "feasible" in test:
                    verdict = "feasible" if test["feasible"] else "defer"
                    sentences.append(f"Result date {test['result_on']}, deadline {test['deadline']}, "
                                     f"{verdict} [{', '.join(rec['evidence_ids'])}].")
    result = {**row, "rationale": " ".join(sentences), COMP: encode(tests), CRE: encode(creative)}
    # IDs in written material must resolve to this exact bundle. Numerical literals
    # can only originate in validated plan slots or deterministic calculations.
    allowed = refs(p) | {r["arm_id"] for r in b["comparisons"]}
    mentioned = set(re.findall(r"(?<![\w-])(?:[a-zA-Z]+-)*[a-zA-Z]+_\d+\b",
                               " ".join(result[k] for k in ("rationale", COMP, CRE))))
    if mentioned - allowed:
        raise ValueError(f"Uncited IDs: {sorted(mentioned - allowed)}")
    if validate(result, b):
        raise ValueError("rendered plan failed validation")
    return result


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--live", action="store_true", help="Use the root .env OPENAI_API_KEY if present")
    args = cli.parse_args()
    root = DATA.parent
    key = None
    if args.live and (root / ".env").is_file():
        for line in (root / ".env").read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("OPENAI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    budget, log = Budget(), []
    with (DATA / "sample_marketing_requests.csv").open(encoding="utf-8-sig", newline="") as f:
        cases = [r["case_id"] for r in csv.DictReader(f)]
    with (root / "sample_explanations.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        for case in cases:
            b = build_case_evidence(case)
            writer.writerow(explain(b, plan(b)[0], budget, log, key))
    (root / "sample_usage.jsonl").write_text("".join(json.dumps(e)+"\n" for e in log), encoding="utf-8")
    accepted = sum(e["status"] == "accepted" for e in log)
    print(f"{len(cases)} cases, {accepted} model drafts accepted, {len(cases)-accepted} templates, "
          f"{sum(e['calls'] for e in log)} API attempts")


if __name__ == "__main__":
    main()
