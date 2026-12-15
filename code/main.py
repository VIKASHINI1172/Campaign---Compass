"""Generate scored plans using the offline Campaign Compass API, one durable trace per case."""
import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from agent.context import apply_approval, contextualize
from agent.rationale import Budget, explain
from creative.review import review
from creative.run import enrich
from data.retrieval import DATA, build_case_evidence, _requests, _brief_files
from evaluation.score_samples import FIELDS, ALLOC, LEFT, parse
from intelligence import analysis
from optimization.allocator import plan
from optimization.validator import validate

CODE = Path(__file__).resolve().parent
ROOT = DATA.parent
TRACES = CODE / "traces"
MODE = "offline-template-v1"


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str,
                                    allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def version():
    sources = [CODE / "main.py", CODE / "creative/observations.json", CODE / "evaluation/score_samples.py"]
    for folder in ("agent", "creative", "data", "intelligence", "optimization"):
        sources.extend(sorted((CODE / folder).glob("*.py")))
    return digest({p.relative_to(CODE).as_posix(): p.read_text(encoding="utf-8") for p in sources})


def fingerprint(bundle, build):
    return digest([MODE, build, bundle])


def reconcile(bundle):
    """Select signed and explicitly revised cohorts without pooling snapshots."""
    req = bundle["request"]
    question = req["question"].lower()
    decisions = []
    dates = {d["delivery_id"]: d["delivery_date"] for d in bundle["deliveries"]}
    for source in ("outcomes", "secondary"):
        groups = defaultdict(list)
        for r in bundle[source]:
            if r["reported_on"] < dates[r["delivery_id"]]:
                continue
            if source == "outcomes":
                if r["event"] != req["success_event"] or r["stage"] != "outcome":
                    continue
            elif r["metric"] != req["secondary_metric"]:
                continue
            groups[r["delivery_id"]].append(r)
        for delivery, rows in groups.items():
            if len(rows) < 2:
                continue
            latest = max(rows, key=lambda r: r["reported_on"])
            chosen = None
            if source == "outcomes":
                if "latest signed seven-day reconciliation" in question:
                    signed = [r for r in rows if (r["measurement_definition"] or "").lower().startswith(
                        "signed seven-day reconciliation")]
                    chosen = max(signed, key=lambda r: r["reported_on"], default=None)
                elif (latest["measurement_definition"] or "").lower().startswith("signed return reconciliation"):
                    chosen = latest
            elif (any(word in question for word in ("latest", "current source audit", "audited rate"))
                  and len({(r["denominator"], r["window_days"]) for r in rows}) == 1
                  and all(r["status"] == "confirmed" for r in rows)):
                chosen = latest
            if chosen:
                excluded = [r["source_id"] for r in rows if r is not chosen]
                decisions.append(dict(delivery=delivery, source=source, selected=chosen["source_id"],
                                      excluded=excluded))
                bundle[source] = [r for r in bundle[source] if r["source_id"] not in excluded]
    return decisions


def generate_case(case_id, *, evidence=None):
    """Public in-process API. All decisions and validation occur before CSV serialization."""
    if not getattr(analysis, "CREATIVE_REVIEW_ENABLED", False):
        raise RuntimeError("Run python3 code/creative/install.py before generating plans.")
    b = evidence if evidence is not None else review(build_case_evidence(case_id))
    if b["request"]["case_id"] != case_id:
        raise ValueError("Case mismatch")
    b = dict(b)
    resolutions = reconcile(b)
    apply_approval(b)
    row, state = plan(b)
    calls = []
    final = contextualize(b, enrich(b, explain(b, row, Budget(), calls)))
    errors = validate(final, b)
    if errors:
        raise ValueError((case_id, errors))
    candidates = analysis.analyze(b)
    trace = dict(case_id=case_id, mode=MODE, request=b["request"], plan_state=state,
                 retrieval={k: [x["source_id"] for x in group] if isinstance(group, list)
                            else group["source_id"] for k, group in b.items()},
                 creative_checks={a["ad_id"]: a["creative_reviews"] for a in b["ads"]
                                  if a.get("creative_reviews")},
                 reconciliations=resolutions, candidates=candidates, comparisons=b["comparisons"], validation_errors=errors,
                 writer_events=calls, usage=dict(api_calls=0, input_tokens=0, output_tokens=0, usd=0),
                 row=final)
    return trace


def save(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, default=str)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def restore(path, signature, b):
    try:
        trace = json.loads(path.read_text(encoding="utf-8"))
        expected = trace.pop("checksum")
        if digest(trace) != expected or trace["fingerprint"] != signature:
            return None
        b = dict(b)
        if trace["reconciliations"] != reconcile(b):
            return None
        apply_approval(b)
        if trace["request"] != b["request"] or validate(trace["row"], b):
            return None
        return trace
    except (FileNotFoundError, KeyError, TypeError, ValueError, AttributeError, UnicodeError):
        return None


def checkpoint(req, build, directory, fresh=False):
    cid = req["case_id"]
    if not re.fullmatch(r"case_\d+", cid):
        raise ValueError("Invalid case ID")
    b = review(build_case_evidence(cid))
    if any(b["request"].get(k) != v for k, v in req.items()):
        raise ValueError("Request changed during run")
    signature = fingerprint(b, build)
    path = directory / (cid + ".json")
    if not fresh:
        cached = restore(path, signature, b)
        if cached:
            return cached, True
    trace = generate_case(cid, evidence=b)
    trace.update(fingerprint=signature, build=build)
    save(path, dict(trace, checksum=digest(trace)))
    return trace, False


def run(fresh=False):
    _requests.cache_clear()
    _brief_files.cache_clear()
    with (DATA/"marketing_requests.csv").open(encoding="utf-8-sig", newline="") as f:
        requests = list(csv.DictReader(f))
    if len(requests) != 500 or len({r["case_id"] for r in requests}) != 500:
        raise ValueError("Expected 500 unique scored requests")
    print("Estimate: 500 offline plans, 0 API calls, 0 API tokens, USD 0.", flush=True)
    TRACES.mkdir(exist_ok=True)
    build = version()
    counts = Counter()
    pending = ROOT / "output.partial.csv"
    with pending.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for i, req in enumerate(requests, 1):
            try:
                trace, reused = checkpoint(req, build, TRACES, fresh)
            except Exception as exc:
                raise RuntimeError(f"Stopped at {req['case_id']}. Rerun to resume.") from exc
            writer.writerow(trace["row"])
            f.flush()
            counts["reused" if reused else "generated"] += 1
            counts[trace["plan_state"]] += 1
            counts["funded" if json.loads(trace["row"][ALLOC]) else "unfunded"] += 1
            if i % 100 == 0:
                print(i, dict(counts), flush=True)
        os.fsync(f.fileno())
    with pending.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if tuple(reader.fieldnames) != FIELDS:
            raise ValueError("Unexpected output header")
        for req, row in zip(requests, reader, strict=True):
            p = parse(row)
            if p["case_id"] != req["case_id"] or (
                    sum(x["allocation_usd"] for x in p[ALLOC]) + p[LEFT] != Decimal(req["budget_usd"])):
                raise ValueError(req["case_id"])
    pending.replace(ROOT / "output.csv")
    print("Saved output.csv and code/traces/")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--fresh", action="store_true", help="Regenerate every case")
    run(cli.parse_args().fresh)
