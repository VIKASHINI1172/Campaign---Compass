"""Evaluate scored rows against traces and read-only evidence. Never writes predictions."""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import main as runner
from data.retrieval import build_case_evidence, DATA, validate_cutoff
from creative.review import review
from evaluation.score_samples import FIELDS, ALLOC, LEFT, MET, CRE, COMP, REF, parse, pair, refs, money, compare
from optimization.validator import validate
from evaluation.review_checks import examine
from agent.context import apply_approval
from agent.rationale import feasibility
from agent.timing import schedule


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate_output(path):
    raw = path.read_bytes()
    require(b"\r" not in raw and raw.endswith(b"\n"), "expected LF line endings")
    with (DATA/"marketing_requests.csv").open(encoding="utf-8-sig", newline="") as f:
        inputs = list(csv.DictReader(f, strict=True))
    requests = {r["case_id"]:r for r in inputs}
    require(len(inputs) == len(requests) == 500, "invalid input coverage")
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        require(tuple(reader.fieldnames or ()) == FIELDS, "invalid header")
        rows = list(reader)
    require(len(rows) == 500 and {r["case_id"] for r in rows} == requests.keys(), "invalid case coverage")
    for row in rows:
        cid = row["case_id"]
        try:
            p = parse(row)
            for k in (ALLOC, MET, CRE, COMP, REF):
                require(json.dumps(json.loads(row[k]), ensure_ascii=False, separators=(",",":"),
                                   allow_nan=False) == row[k], "noncompact JSON in " + k)
            require(sum(money(p).values()) + p[LEFT] == D(requests[cid]["budget_usd"]), "budget imbalance")
            for m in p[MET]:
                for group in ("primary", "secondary"):
                    if m[group]["status"] == "pending":
                        require(m[group]["value"] is None, "pending metric with value")
        except Exception as exc:
            raise ValueError(f"{cid} {exc}") from exc
    return requests, rows


def audit(req, row, build):
    cid = req["case_id"]
    trace = json.loads((runner.TRACES/(cid+".json")).read_text(encoding="utf-8"))
    require(trace.pop("checksum") == runner.digest(trace), "trace checksum")
    require(trace["case_id"] == cid and trace["row"] == row, "trace/row mismatch")
    b = review(build_case_evidence(cid))
    validate_cutoff(b)
    require(trace["fingerprint"] == runner.fingerprint(b, build), "stale inputs or implementation")
    require(all(trace["request"][k] == v for k,v in req.items()), "request mismatch")
    require(trace["reconciliations"] == runner.reconcile(b), "selection mismatch")
    apply_approval(b)
    for key, group in b.items():
        ids = [x["source_id"] for x in group] if isinstance(group,list) else group["source_id"]
        require(trace["retrieval"][key] == ids, "trace source mismatch " + key)
    errors = validate(row,b)
    require(not errors and not trace["validation_errors"], str(errors))
    p = parse(row)
    cited = refs(p)
    mentioned = set(re.findall(r"\b(?:ad|delivery|case|scope|ab-test|ad-limit|outcome-report|secondary-report|video-segment)_\d+\b",
                               " ".join(row[k] for k in ("rationale", CRE, COMP))))
    require(mentioned <= cited, "uncited IDs")
    metrics = {pair(m):m for m in p[MET]}
    scopes = {s["scope_id"]:s for s in b["scopes"]}
    ads = {a["ad_id"]:a for a in b["ads"]}
    totals = Counter()
    flags = []
    proof = []
    counts = {}
    for (aid,sid), amount in money(p).items():
        scope = scopes[sid]
        require(scope["eligible"] and ads[aid]["ad_source"] == "campaign", "ineligible")
        require(ads[aid].get("request_approval", ("",True))[1], "request approval")
        totals[sid] += amount
        cap = scope["max_spend_usd"]
        require(cap is None or totals[sid] <= D(str(cap)), "aggregate scope cap")
        limits = [l for l in b["limits"] if (l["ad_id"], l["scope_id"]) == (aid,sid)
                  and l["max_spend_usd"] is not None]
        if limits:
            current = max(limits, key=lambda l:(l["effective_on"],l["reported_on"]))
            require(amount <= D(str(current["max_spend_usd"])), "active limit")
        ds = {d["delivery_id"]:d for d in b["deliveries"] if (d["ad_id"],d["scope_id"]) == (aid,sid)}
        spend = sum(D(str(d["spend_usd"])) for d in ds.values())
        count = n = den = 0
        for did,d in ds.items():
            outcomes = [o for o in b["outcomes"] if o["delivery_id"] == did and o["stage"] == "outcome"
                        and o["event"] == req["success_event"] and o["reported_on"] >= d["delivery_date"]]
            checks = [o for o in b["secondary"] if o["delivery_id"] == did and o["metric"] == req["secondary_metric"]
                      and o["reported_on"] >= d["delivery_date"]]
            for pool in (outcomes, checks):
                require(pool, "missing source")
                chosen = max(pool,key=lambda r:r["reported_on"])
                require(chosen["status"] == "confirmed" and chosen["source_id"] in cited, "unsupported report")
                if pool is outcomes:
                    count += chosen["count"]
                else:
                    n += chosen["numerator"]
                    den += chosen["denominator"]
        threshold = D(req["secondary_limit_pct"])*den
        require(den and (n*100 <= threshold if req["secondary_operator"] == "<=" else n*100 >= threshold),
                "raw secondary limit")
        m = metrics[aid,sid]
        require(count > 0 and count == m["qualifying_outcomes"] and spend == m["spend_usd"], "cohort sums")
        require((n,den) == (m["secondary"]["numerator"],m["secondary"]["denominator"]), "review sums")
        if req["objective"] == "cost_per_outcome":
            require(round(spend/count,2) == m["primary"]["value"], "cost calculation")
        elif req["objective"] == "max_confirmed_outcomes":
            require(count == m["primary"]["value"], "outcome count")
        else:
            candidate = next(x for x in trace["candidates"] if pair(x)==(aid,sid))
            unit = D(candidate["diagnostics"]["unit_after_incentive_usd"])
            require(round(unit*count-spend,2) == m["primary"]["value"], "contribution arithmetic")
        counts[aid,sid] = count
        proof.append(f"{aid} in {sid} USD {amount} · {count} outcomes · {n}/{den} reviewed events")
    arms = defaultdict(set)
    for x in b["comparisons"]:
        arms[x["comparison_id"]].add(x["arm_id"])
    analyzed = set()
    proposals = []
    for t in p[COMP]:
        if t["status"] == "analyzed":
            test = t["comparison_id"]
            require(test in cited and set(t["arms"]) == arms[test], "arm mismatch")
            require(all(a in t["finding"] for a in arms[test]), "missing arm finding")
            analyzed.add(test)
        else:
            proposals.append(t)
            require(t.get("location") and req["secondary_metric"] in t["decision_rule"], "test detail")
            expected = feasibility(req["question"],p[LEFT])
            for l in b["limits"]:
                if l["source_id"] in cited and "day zero" in l["reason"]:
                    expected = schedule(l["reason"], req, p[LEFT])
            for k,v in expected.items():
                require(t.get(k) == v, "test terms " + k)
    if set(arms)-analyzed:
        flags.append("comparison coverage")
    q = req["question"].lower()
    resolved, detail = examine(b,p,row["rationale"],counts)
    if not resolved:
        flags.append("additional evidence check incomplete")
    elif detail:
        proof.append(detail)
    if any(w in q for w in ("separate test slot","propose one","design a test","draft a controlled test")) and not proposals:
        flags.append("requested test")
    if not proof:
        proof = ["Hold · " + ", ".join(sorted({reason for c in trace["candidates"] for reason in c["reasons"]}))[:150]]
    if any(r["errors"] for a in trace["creative_checks"].values() for r in a.values()):
        flags.append("media unavailable")
    require(trace["mode"] == "offline-template-v1" and all(e["calls"]==0 for e in trace["writer_events"])
            and all(n==0 for n in trace["usage"].values()), "unexpected model use")
    note = " / ".join(proof) + f". USD {p[LEFT]} left. {len(cited)} sources, {len(analyzed)} comparisons, {len(proposals)} proposals."
    if flags:
        note += " Check " + ", ".join(flags) + "."
    return ("REVIEW" if flags else "PASS"),note


def reports():
    requests, rows = validate_output(runner.ROOT/"output.csv")
    require({p.stem for p in runner.TRACES.glob("*.json")} == requests.keys(), "trace coverage")
    build = runner.version()
    counts = Counter()
    lines = []
    for row in rows:
        cid = row["case_id"]
        try:
            verdict, note = audit(requests[cid],row,build)
        except Exception as exc:
            verdict, note = "FAIL", f"{type(exc).__name__} {exc}"
        counts[verdict] += 1
        lines.append(f"| {cid} | {verdict} | {note.replace('|','/')} |")
    print(counts)
    report = f"""# Campaign Compass · Scored decisions

{counts['PASS']} PASS · {counts['REVIEW']} REVIEW · {counts['FAIL']} FAIL

PASS means the programmed checks passed. REVIEW flags a question requiring additional judgment. FAIL means a checked condition failed. No hidden answers or official weights were available.

The evaluator verifies request and cutoff provenance, cited records, replayed selection, creative permissions, arm IDs, reported test terms, caps, balances, counts, and arithmetic. It independently aggregates funded delivery reports and checks raw protected rates. It shares the planner's reconciliation rules, unit-value parsing, visual classifications and test pricing helpers. It cannot prove optimality, causal claims, or complete prose coverage. Each ID maps to its corresponding JSON record under traces/.

| Case | Verdict | Decision and supporting checks |
|---|---|---|
"""
    (HERE/"evaluation.md").write_text(report+"\n".join(lines)+"\n",encoding="utf-8")
    require(not counts["FAIL"], "see evaluation.md")
    sha = sha256((runner.ROOT/"output.csv").read_bytes()).hexdigest()
    usage = f"""# Final run usage

The scored run processed {len(rows)} requests through the offline renderer. All case traces record zero external model calls. The configured optional text model was disabled. The visual descriptions were prepared during development and read locally.

| Provider and model | Calls | Input tokens | Output tokens | Total tokens | Estimated USD |
|---|---:|---:|---:|---:|---:|
| None · offline templates | 0 | 0 | 0 | 0 | 0.00 |
| Overall | 0 | 0 | 0 | 0 | 0.00 |

Average per request was 0 tokens and USD 0.00. This measures inference for the run that generated the CSV. It excludes development conversations, prior visual review, infrastructure and local CPU time.

Output SHA-256 `{sha}`.
"""
    (HERE/"usage_report.md").write_text(usage,encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:] == ["--validate-only"]:
        validate_output(runner.ROOT/"output.csv")
        print("500 cases, exact header, UTF-8 LF, compact JSON and balanced budgets")
    else:
        reports()
