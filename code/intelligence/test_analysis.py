import csv
import json
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from data.retrieval import DATA, build_case_evidence
from intelligence.analysis import analyze, analyze_case
from intelligence.metrics import performance, protected, wilson


def key(row):
    return row["ad_variant_id"], row["scope"]["scope_id"]


class MetricsTests(unittest.TestCase):
    def test_samples(self):
        checked = funded = 0
        with (DATA / "sample_output.csv").open(encoding="utf-8-sig", newline="") as f:
            plans = list(csv.DictReader(f))
        for plan in plans:
            case = plan["case_id"]
            rows = {key(x): x for x in analyze_case(case)}
            for x in json.loads(plan["decision_metrics_json"], parse_float=D):
                with self.subTest(case=case, placement=key(x)):
                    actual = rows[key(x)]
                    for field in ("spend_usd", "qualifying_outcomes"):
                        if field in x:
                            self.assertEqual(actual[field], x[field])
                    for group in ("primary", "secondary"):
                        for field, expected in x[group].items():
                            value = actual[group][field]
                            if field == "value" and expected is not None:
                                self.assertLessEqual(abs(value - expected), D("0.005"), (value, expected))
                            else:
                                self.assertEqual(value, expected)
                    checked += 1
            for x in json.loads(plan["allocations_json"]):
                row = rows[key(x)]
                self.assertTrue(row["eligible"], (case, key(x), row["reasons"]))
                self.assertLessEqual(x["allocation_usd"], row["ceiling_usd"])
                funded += 1
        print(len(plans), "plans,", checked, "metric pairs,", funded, "funded checks")
        self.assertEqual((len(plans), checked, funded), (37, 270, 59))

    def test_rates(self):
        self.assertEqual(performance(20, 200, 10, 2, 1, 4, 60),
                         dict(ctr_pct=5, cpc_usd=2, conversion_rate_pct=20,
                              cost_per_outcome=10, return_rate_pct=25, roas=3))
        self.assertIsNone(performance(5, 10, 0, 0)["cost_per_outcome"])
        self.assertIsNone(performance(5, 10, 0, 0)["roas"])
        self.assertGreater(wilson(0, 1)[1], 75)
        self.assertIsNone(wilson(0, 0))

    def test_boundaries(self):
        req = build_case_evidence("case_01")["request"]
        self.assertTrue(protected(req, 1, 10, "confirmed")["meets_limit"])
        self.assertFalse(protected(req, 10001, 100000, "confirmed")["meets_limit"])
        self.assertIsNone(protected(req, 0, 0, "confirmed")["meets_limit"])
        self.assertIsNone(protected(req, 0, 10, "pending")["meets_limit"])
        req["secondary_operator"] = ">="
        self.assertFalse(protected(req, 0, 10, "confirmed")["meets_limit"])

    def test_missing_conflict_and_zero(self):
        for mode in ("missing", "conflict", "zero", "partial_window"):
            b = build_case_evidence("case_01")
            row = next(r for r in analyze(b) if r["eligible"])
            report = next(o for o in b["outcomes"] if o["source_id"] in row["source_ids"])
            if mode == "missing":
                b["outcomes"].remove(report)
            elif mode == "conflict":
                b["outcomes"].append(dict(report, count=1, source_id="other"))
            elif mode == "zero":
                report["count"] = 0
            else:
                report["status"] = mode
            result = next(x for x in analyze(b) if key(x) == key(row))
            self.assertFalse(result["eligible"])
            self.assertIsNone(result["primary"]["value"])

    def test_pool_and_caps(self):
        b = build_case_evidence("case_01")
        x = next(r for r in analyze(b) if r["ad_cap_usd"] == 55)
        d = next(d for d in b["deliveries"] if d["delivery_id"] in x["source_ids"])
        b["deliveries"].append(dict(d, delivery_id="second", source_id="second"))
        for group in ("outcomes", "secondary"):
            b[group].extend([dict(r, delivery_id="second", source_id="second-" + r["source_id"])
                             for r in b[group] if r["delivery_id"] == d["delivery_id"]])
        def changed():
            return next(r for r in analyze(b) if key(r) == key(x))
        self.assertEqual(changed()["qualifying_outcomes"], 2*x["qualifying_outcomes"])
        self.assertEqual(changed()["primary"], x["primary"])
        self.assertEqual(changed()["ceiling_usd"], 55)
        scope = next(s for s in b["scopes"] if s["scope_id"] == d["scope_id"])
        scope["max_spend_usd"] = 21
        self.assertEqual(changed()["ceiling_usd"], 21)
        scope["eligible"] = 0
        self.assertFalse(changed()["eligible"])
        scope["eligible"] = 1
        b["limits"][0]["remaining_capacity"] = 0
        self.assertFalse(changed()["eligible"])

    def test_signed_terms(self):
        x = next(r for r in analyze_case("case_59") if r["ad_variant_id"] == "ad_101"
                 and r["ad_cap_usd"] is not None)
        self.assertEqual(x["diagnostics"]["unit_after_incentive_usd"], D("8.65"))
        self.assertEqual(x["diagnostics"]["forecast"]["net_value"], D("46.65"))
        self.assertEqual(x["diagnostics"]["forecast"]["status"], "projected")
        self.assertEqual({r["diagnostics"]["unit_after_incentive_usd"] for r in
                          analyze_case("case_36")}, {22, 25})

    def test_test_only(self):
        self.assertEqual(analyze_case("case_34")[0]["classification"], "test")
        self.assertFalse(any(r["eligible"] for r in analyze_case("case_71")))
        self.assertFalse(any(r["eligible"] for r in analyze_case("case_388")
                             if r["ad_variant_id"] == "ad_217"))
        b = build_case_evidence("case_43")
        b["request"]["question"] = "Require at least 21 confirmed outcomes before funding."
        self.assertTrue(all(x["classification"] == "test" for x in analyze(b)))

    def test_scored_coverage(self):
        with (DATA / "marketing_requests.csv").open(encoding="utf-8-sig", newline="") as f:
            cases = list(csv.DictReader(f))
        self.assertEqual(len(cases), 500)
        for req in cases:
            for row in analyze_case(req["case_id"]):
                self.assertEqual(row["primary"]["name"], req["objective"])
                if row["eligible"]:
                    self.assertIs(row["secondary"]["meets_limit"], True)
                    self.assertEqual(row["primary"]["status"], "confirmed")
                    self.assertGreater(row["ceiling_usd"], 0)


if __name__ == "__main__":
    unittest.main()
