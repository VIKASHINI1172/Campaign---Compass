"""Additional decision checks after independent funded-report reconciliation."""
import re
from decimal import Decimal
from evaluation.score_samples import CRE, refs, money


def examine(b, p, rationale, counts):
    req = b["request"]
    q = req["question"].lower()
    cited, funded = refs(p), set(money(p))
    if "unproven" in q and "at least" in q:
        match = re.search(r"at least (\d+) confirmed outcomes", q)
        if not match or not funded or set(counts) != funded:
            return False, "Missing funded evidence for minimum"
        floor = int(match[1])
        return (min(counts.values()) >= floor and f"{floor}-outcome floor" in rationale,
                f"Strict floor {floor}, lowest confirmed funded count {min(counts.values())}. No exemption assumed")
    if "reference extract" in q:
        did = re.search(r"delivery_\d+", q)[0]
        d = next(x for x in b["deliveries"] if x["delivery_id"] == did)
        sid = d["scope_id"]
        scopes = {s["scope_id"]:s for s in b["scopes"]+b["peer_scopes"]}
        target = next(iter(money(p)))[1]
        diffs = [key for key in "country region audience channel device os language age_band".split()
                 if scopes[sid][key] != scopes[target][key]]
        rate = Decimal(d["interactions"]*100)/d["impressions"]
        reports = [o for o in b["outcomes"] if o["delivery_id"]==did]
        matches = any(o["status"]=="confirmed" and o["stage"]=="outcome"
                      and o["event"]==req["success_event"] for o in reports)
        ok = (not scopes[sid]["eligible"] and sid not in {s for _,s in funded}
              and d["status"]=="confirmed" and {did,sid,target} <= cited
              and all(o["source_id"] in cited for o in reports)
              and ("event name matches" if matches else "No confirmed matching outcome") in rationale
              and (", ".join(diffs) if diffs else "Same listed targeting fields") in rationale
              and f"{d['interactions']}/{d['impressions']} interactions per impression ({rate:.2f}%)" in rationale
              and "context only" in rationale and "concurrent client control" in rationale)
        if "peer creative" in q:
            ok = ok and any(a["ad_source"]=="peer" and a["ad_id"] in cited
                            and a["ad_id"] in item["evidence_ids"]
                            and item["reference"]==" ".join(a["ad_copy"].split())
                            and item["ad_variant_id"] in {k for k,_ in funded}
                            for a in b["ads"] for item in p[CRE])
        return ok, f"{did} engagement {rate:.2f}%, {len(diffs)} targeting differences, event match {matches}, context only"
    if "worst-case" in q:
        total, settled, errors = map(int,re.search(
            r"fixed (\d+)-checkout cohort.*?(\d+) have been adjudicated.*?records (\d+) misroutes",q).groups())
        reports = {}
        for x in sorted(b["secondary"],key=lambda r:r["reported_on"]):
            if x["metric"]==req["secondary_metric"]:
                reports[x["delivery_id"]] = x
        pending = [r for r in reports.values() if r["status"]=="pending"]
        if len(pending)!=1 or not 0<=errors<=settled<=total:
            return False, "Ambiguous unresolved cohort"
        audit = pending[0]
        d = next(x for x in b["deliveries"] if x["delivery_id"]==audit["delivery_id"])
        rates = [Decimal(100*k)/total for k in range(errors,errors+total-settled+1)]
        accepted = [i for i,r in enumerate(rates) if r<=Decimal(req["secondary_limit_pct"])]
        verdict = "passes" if len(accepted)==len(rates) else "fails"
        bounds = f"{rates[0]}% to {rates[-1]}%, with room for {max(accepted,default=0)} additional misroutes"
        spanish = any(x["delivery_id"] == d["delivery_id"] and "treatment" in x["changed_element"]
                      and "to Spanish" in x["changed_element"] for x in b["comparisons"])
        ok = (spanish and audit["denominator"]==total and audit["numerator"] is None
              and {audit["source_id"],d["delivery_id"],req["case_id"]}<=cited
              and (d["ad_id"],d["scope_id"]) not in funded and bounds in rationale
              and f"worst case {verdict}" in rationale and "Hold pending confirmation" in rationale)
        return ok, f"{audit['source_id']} pending, {bounds}, worst case {verdict}. Confirmed-only rule applies"
    return True, ""
