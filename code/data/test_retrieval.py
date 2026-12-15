"""Run python3 code/data/test_retrieval.py from the checkout."""
import csv
import json
import unittest
from collections import Counter
from datetime import date, timedelta

if __package__:
    from .retrieval import DATA, build_case_evidence, validate_cutoff, _report
else:
    from retrieval import DATA, build_case_evidence, validate_cutoff, _report


def read(name):
    with (DATA / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class RetrievalTests(unittest.TestCase):
    def test_cutoffs(self):
        requests = read("marketing_requests") + read("sample_marketing_requests")
        self.assertEqual(len(requests), 537)
        statuses = Counter()
        for req in requests:
            case = req["case_id"]
            b = build_case_evidence(case)
            self.assertEqual(req["as_of"], b["request"]["as_of"])
            self.assertTrue(all(s["case_id"] == case for s in b["scopes"]))
            self.assertTrue(all(a["campaign_id"] == req["campaign_id"] for a in b["ads"]))
            ids = {r["delivery_id"] for r in b["deliveries"]}
            for key, group in b.items():
                for row in group if isinstance(group, list) else [group]:
                    self.assertTrue(row["source_id"])
                    statuses[row["status"]] += 1
                    if "delivery_id" in row:
                        self.assertIn(row["delivery_id"], ids)
                    if key in ("request", "brief", "ads", "scopes", "peer_scopes"):
                        continue
                    fields = ["delivery_date"] if key == "deliveries" else ["reported_on"]
                    if key == "limits":
                        fields.append("effective_on")
                    for field in fields:
                        self.assertLessEqual(row[field], req["as_of"], (case, row))
        self.assertEqual(set(statuses), {"confirmed", "pending", "partial_window", "unavailable"})
        print("537 cases, record occurrences", statuses)

    def test_injected_future(self):
        b = build_case_evidence("case_01")
        day = date.fromisoformat(b["request"]["as_of"])
        for field in ("reported_on", "effective_on", "delivery_date"):
            b["probe"] = [{"source_id": "probe", field: day.isoformat()}]
            validate_cutoff(b)
            b["probe"][0][field] = (day + timedelta(days=1)).isoformat()
            with self.assertRaisesRegex(ValueError, field):
                validate_cutoff(b)

    def test_missing_zero_and_partial(self):
        base = dict(report_id="test", settles_on=None, count=0)
        for changes, expected in [({}, "confirmed"), (dict(count=None), "unavailable"),
                                  (dict(count=None, settles_on="2030-01-01"), "pending"),
                                  (dict(denominator=0), "unavailable"),
                                  (dict(measurement_definition="Final day is incomplete."), "partial_window")]:
            self.assertEqual(_report({**base, **changes}, "count")["status"], expected)

    def test_samples(self):
        plans = read("sample_output")
        self.assertEqual(len(plans), 37)
        refs = checks = 0
        for plan in plans:
            case = plan["case_id"]
            b = build_case_evidence(case)
            found = {r["source_id"] for group in b.values()
                     for r in (group if isinstance(group, list) else [group])}
            citations = json.loads(plan["evidence_refs_json"])
            refs += len(citations)
            self.assertFalse({r["source_id"] for r in citations} - found, case)
            for m in json.loads(plan["decision_metrics_json"]):
                ids = {d["delivery_id"] for d in b["deliveries"]
                       if d["ad_id"] == m["ad_variant_id"]
                       and d["scope_id"] == m["scope"]["scope_id"]}
                self.assertTrue(ids, (case, m))
                for metric, source, field, target in [
                    ("primary", "outcomes", "event", b["request"]["success_event"]),
                    ("secondary", "secondary", "metric", b["request"]["secondary_metric"])]:
                    statuses = {r["status"] for r in b[source]
                                if r["delivery_id"] in ids and r[field] == target}
                    self.assertIn(m[metric]["status"], statuses or {"unavailable"}, (case, m))
                    checks += 1
        print("37 plans,", refs, "citations,", checks, "metric status checks")


if __name__ == "__main__":
    unittest.main()
