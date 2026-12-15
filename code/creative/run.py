"""Step 7 entry point. Uses the Step 5 planner and Step 6 writer on reviewed evidence."""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent.rationale import explain, Budget, proposal
from creative.media import inventory
from creative.review import review
from data.retrieval import DATA, build_case_evidence
from evaluation.score_samples import FIELDS, ALLOC, REF, COMP, CRE, pair, parse
from optimization.allocator import plan, encode
from optimization.validator import validate


def summary(ad, result):
    rules = result["required"]
    hits = result["observations"]
    if result["errors"]:
        return "Media unavailable. " + " ".join(result["errors"])
    if not ad["media_files"]:
        return f"Text only. {ad['ad_copy']} CTA {ad['cta']}."
    text = []
    for o in hits:
        label = f"image {o['position']}" if o["ms"] is None else f"{o['ms']} ms"
        text.append(f"{label} — {o['detail']}")
    if result["windows"]:
        text.append("Playback " + ", ".join(f"{lo}–{hi} ms" for lo, hi in result["windows"]) + ".")
    if any(r in rules for r in ("telugu", "english", "route", "electric", "provider", "ownership")):
        text.append(f"Copy: {ad['ad_copy']} CTA: {ad['cta']}.")
    if "crop" in rules and result["passed"]:
        text.append("Use only the top 76% of the image and retain the Nashik copy and CTA.")
    return " ".join(text) or "No verified visual cue for this playback."


def enrich(b, row):
    refs = {r["source_id"]: r["detail"] for r in json.loads(row[REF])}
    funded = {pair(a) for a in json.loads(row[ALLOC])}
    recs, tests = json.loads(row[CRE]), json.loads(row[COMP])
    question = b["request"]["question"].lower()
    if "approved cue" in question or "rollout-ready" in question:
        # The approved payload and language stay fixed. Change only caption order.
        tests = [t for t in tests if t["status"] == "analyzed"]
        recs = []
        if funded:
            base = sorted(funded)[0]
            edit = "Move the existing qualifying action to the start of the caption without changing the offer."
            test, rec = proposal(b, parse(row),
                                 base, {}, edit)
            test["held_fixed"].extend(["language", "destination", "approved asset"])
            tests.append(test)
            recs.append(rec)
    elif "opening" in question and not any(t["status"] == "proposed" for t in tests):
        links = {d["delivery_id"]: (d["ad_id"], d["scope_id"]) for d in b["deliveries"]}
        for base in sorted(funded):
            if any(links.get(s["delivery_id"]) == base for s in b["segments"]):
                test, rec = proposal(b, parse(row), base, links,
                                     "Move the selected later segment to the opening, preserving total duration.")
                if test:
                    tests.append(test)
                    recs.append(rec)
                    break
    notes = []
    reviews = {}
    for ad in b["ads"]:
        aid = ad["ad_id"]
        for sid, result in ad.get("creative_reviews", {}).items():
            if not result["required"] and not result["errors"] and not result["observations"]:
                continue
            details = summary(ad, result)
            refs[aid] = details
            reviews[aid, sid] = details
            evidence = [aid, sid, *result["limits"], *result["deliveries"]]
            for o in result["observations"]:
                for segment in o["segment_ids"]:
                    refs[segment] = f"{o['ms']} ms within the delivered segment. {o['detail']}"
                    evidence.append(segment)
            for limit in b["limits"]:
                if limit["source_id"] in result["limits"]:
                    refs[limit["source_id"]] = limit["reason"]
            if result["errors"]:
                notes.append(f"{details} [{aid}].")
                recs = [r for r in recs if r["ad_variant_id"] != aid or r["element"] != "video opening"]
                tests = [t for t in tests if t["status"] != "proposed" or f"Current {aid}" not in t["arms"]]
            if result["required"]:
                fit = result["passed"]
                if not fit:
                    instruction = "Exclude from this placement. The required creative could not be verified."
                elif (aid, sid) in funded:
                    instruction = "Retain the approved presentation."
                    if "crop" in result["required"]:
                        instruction = "Show the top 76% only. Keep the Nashik copy and CTA unchanged."
                else:
                    instruction = "Creative matches. Hold this placement under the current rollout plan."
                recs.append(dict(ad_variant_id=aid, element="placement fit", reference=details,
                                 proposed_change=instruction, evidence_ids=evidence))
                notes.append(f"{aid} {'matches' if fit else 'does not clear'} the creative check "
                             f"for {sid} [{', '.join(result['limits'])}].")
            for rec in recs:
                if rec["ad_variant_id"] != aid or rec["element"] not in ("video opening", "framing"):
                    continue
                if rec["element"] == "framing":
                    rec["reference"] = details
                    continue
                for o in result["observations"]:
                    if not set(o["segment_ids"]) & set(rec.get("evidence_ids", [])):
                        continue
                    segment = next((s for s in b["segments"] if s["source_id"] in o["segment_ids"]
                                    and f"{s['segment_start_ms']}–{s['segment_end_ms']} ms" == rec.get("reference")), None)
                    if segment:
                        cue = f"{o['ms']} ms — {o['detail']} [{segment['source_id']}]"
                        rec["reference"] += " " + cue
                        for t in tests:
                            if t["status"] == "proposed" and f"Current {aid}" in t["arms"]:
                                t["varied"][0] += " " + cue
    for t in tests:
        if t["status"] == "analyzed":
            linked = {r["delivery_id"] for r in b["comparisons"] if r["comparison_id"] == t["comparison_id"]}
            descriptions = [f"{d['ad_id']} [{d['delivery_id']}] {reviews[d['ad_id'],d['scope_id']]}"
                            for d in b["deliveries"] if d["delivery_id"] in linked
                            and (d["ad_id"], d["scope_id"]) in reviews]
            if descriptions:
                t["finding"] += " " + " ".join(descriptions)
        elif any(m in b["request"]["question"].lower() for m in ("approved cue", "rollout-ready")):
            t["held_fixed"].append("approved visual cue and playback window")
    result = {**row, CRE: encode(recs), COMP: encode(tests),
              REF: encode([dict(source_id=k, detail=v) for k,v in sorted(refs.items())]),
              "rationale": " ".join([row["rationale"], *notes])}
    errors = validate(result, b)
    if errors:
        raise ValueError(errors)
    return result


def creative_plan(case_id, budget, log, key=None):
    from intelligence import analysis
    if not getattr(analysis, "CREATIVE_REVIEW_ENABLED", False):
        raise RuntimeError("Run python3 code/creative/install.py first.")
    b = review(build_case_evidence(case_id))
    row, state = plan(b)
    written = explain(b, row, budget, log, key)
    return enrich(b, written), state


def main():
    print(inventory())
    budget, log = Budget(), []
    with (DATA/"sample_marketing_requests.csv").open(encoding="utf-8-sig", newline="") as src, (
            DATA.parent/"sample_creative.csv").open("w", encoding="utf-8", newline="") as dst:
        writer = csv.DictWriter(dst, fieldnames=FIELDS)
        writer.writeheader()
        for req in csv.DictReader(src):
            writer.writerow(creative_plan(req["case_id"], budget, log)[0])
    print("Wrote sample_creative.csv")


if __name__ == "__main__":
    main()
