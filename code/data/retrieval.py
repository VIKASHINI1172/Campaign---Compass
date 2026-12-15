"""Point-in-time evidence. Status describes the source, never funding eligibility."""
import csv
from datetime import date
from functools import lru_cache

if __package__:
    from .database import databases
    from .data_loader import DATA, load_briefs
else:
    from database import databases
    from data_loader import DATA, load_briefs


@lru_cache(maxsize=1)
def _requests():
    # Never open worked outputs in the retrieval path.
    result = {}
    for name in ("marketing_requests", "sample_marketing_requests"):
        with (DATA / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if row["case_id"] in result:
                    raise ValueError("Duplicate case")
                result[row["case_id"]] = row
    return result


def _tag(row, key, status="confirmed"):
    return dict(row, source_id=row[key], status=status)


@lru_cache(maxsize=1)
def _brief_files():
    return load_briefs()


def brief(campaign):
    path = DATA / "campaign_briefs" / _brief_files()[campaign]
    return _tag(dict(campaign_id=campaign, text=path.read_text(encoding="utf-8")), "campaign_id")


def ad_catalog(db, campaign):
    return [dict(_tag(r, "ad_id"), media_files=r["media_path"].splitlines())
            for r in db.execute("SELECT * FROM ads WHERE campaign_id=?", (campaign,))]


def case_scopes(db, case_id):
    return [_tag(r, "scope_id") for r in db.execute(
        "SELECT * FROM case_scopes WHERE case_id=?", (case_id,))]


def _marks(values):
    return ",".join("?" for _ in values)


def delivery(dbs, scopes, ads, cutoff):
    """Only attach unassigned scopes via this campaign's peer creatives."""
    clients = {a["ad_id"] for a in ads if a["ad_source"] == "campaign"}
    peers = {a["ad_id"] for a in ads if a["ad_source"] == "peer"}
    ids = {s["scope_id"] for s in scopes}
    results, peer_ids = [], set()
    for r in dbs["delivery_report"].execute(
            "SELECT * FROM delivery_report WHERE delivery_date<=?", (cutoff,)):
        if r["ad_id"] in peers:
            peer_ids.add(r["scope_id"])
        elif r["scope_id"] not in ids or r["ad_id"] not in clients:
            continue
        results.append(_tag(r, "delivery_id"))
    linked = [_tag(r, "scope_id") for r in dbs["case_scopes"].execute(
        f"SELECT * FROM case_scopes WHERE case_id IS NULL AND scope_id IN ({_marks(peer_ids)})",
        tuple(peer_ids))]
    allowed = ids | {s["scope_id"] for s in linked}
    return [r for r in results if r["scope_id"] in allowed], linked


def _published(db, table, ids, cutoff):
    # Table names are private constants. All external values are bound.
    return db.execute(f"SELECT * FROM {table} WHERE reported_on<=? "
                      f"AND delivery_id IN ({_marks(ids)})", (cutoff, *ids))


def _report(row, value):
    data = dict(row)
    # A schedule published by the cutoff is not a future observation.
    expected = data.pop("settles_on")
    status = "confirmed"
    if data[value] is None:
        status = "pending" if expected else "unavailable"
    elif data.get("denominator", 1) in (0, None):
        status = "unavailable"
    else:
        definition = (data.get("measurement_definition") or "").lower()
        if "final day is incomplete" in definition or "partial export" in definition:
            status = "partial_window"
        elif "dashboard placeholder" in definition:
            status = "unavailable"
    return _tag(dict(data, expected_settlement=expected), "report_id", status)


def outcomes(db, ids, cutoff):
    return [_report(r, "count") for r in _published(db, "outcome_reports", ids, cutoff)]


def secondary(db, ids, cutoff):
    return [_report(r, "numerator") for r in _published(db, "secondary_reports", ids, cutoff)]


def ad_limits(db, scopes, cutoff):
    return [_tag(r, "limit_id") for r in db.execute(
        f"SELECT * FROM ad_limits WHERE reported_on<=? AND effective_on<=? "
        f"AND scope_id IN ({_marks(scopes)})", (cutoff, cutoff, *scopes))]


def ab_tests(db, ids, cutoff):
    return [_tag(r, "comparison_id") for r in _published(db, "ab_tests", ids, cutoff)]


def video_segments(db, ids, cutoff):
    return [_tag(r, "segment_report_id") for r in
            _published(db, "video_segment_metrics", ids, cutoff)]


def validate_cutoff(bundle):
    cutoff = date.fromisoformat(bundle["request"]["as_of"])
    for group in bundle.values():
        for row in group if isinstance(group, list) else [group]:
            for key in ("delivery_date", "reported_on", "effective_on"):
                if key in row and date.fromisoformat(row[key]) > cutoff:
                    raise ValueError(f"Future {key}: {row['source_id']}")


def build_case_evidence(case_id):
    req = _tag(_requests()[case_id], "case_id")
    campaign, cutoff = req["campaign_id"], req["as_of"]
    with databases() as d:
        scopes = case_scopes(d["case_scopes"], case_id)
        ads = ad_catalog(d["ads"], campaign)
        deliveries, peers = delivery(d, scopes, ads, cutoff)
        ids = [r["delivery_id"] for r in deliveries]
        result = dict(request=req, brief=brief(campaign), ads=ads, scopes=scopes,
                      peer_scopes=peers, deliveries=deliveries,
                      outcomes=outcomes(d["outcome_reports"], ids, cutoff),
                      secondary=secondary(d["secondary_reports"], ids, cutoff),
                      limits=ad_limits(d["ad_limits"], [s["scope_id"] for s in scopes], cutoff),
                      comparisons=ab_tests(d["ab_tests"], ids, cutoff),
                      segments=video_segments(d["video_segment_metrics"], ids, cutoff))
    validate_cutoff(result)
    return result
