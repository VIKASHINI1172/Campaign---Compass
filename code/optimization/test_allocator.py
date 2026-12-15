"""Run python3 code/optimization/test_allocator.py from the checkout."""
import csv
import json
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from optimization import allocator as a
from optimization.validator import validate
from evaluation.score_samples import parse, money, refs, MET, LEFT, ALLOC, REF, pair


def change(row, amounts, budget):
    return {**row, ALLOC: json.dumps(amounts),
            LEFT: str(D(budget) - sum(D(str(r["allocation_usd"])) for r in amounts))}


class AllocationTests(unittest.TestCase):
    def setUp(self):
        self.b = a.build_case_evidence("case_01")
        self.row, _ = a.plan(self.b)

    def test_sample_agreement(self):
        with (a.DATA / "sample_output.csv").open(encoding="utf-8-sig", newline="") as f:
            gold = list(csv.DictReader(f))
        self.assertEqual(len(gold), 37)
        for g in gold:
            with self.subTest(case=g["case_id"]):
                bundle = a.build_case_evidence(g["case_id"])
                row, state = a.plan(bundle)
                self.assertEqual(state, "valid")
                self.assertFalse(validate(row, bundle))
                p, reference = parse(row), parse(g)
                self.assertEqual(money(p), money(reference))
                self.assertEqual(p[LEFT], reference[LEFT])
                self.assertEqual({pair(x) for x in p[MET]}, {pair(x) for x in reference[MET]})
                self.assertTrue(refs(reference) <= refs(p))

    def test_bad_fields(self):
        for key, value in [(LEFT, "0"), (ALLOC, "{}"), (ALLOC, "[null]"),
                           (MET, "[]"), (REF, "[]"), ("case_id", "other")]:
            self.assertTrue(validate({**self.row, key: value}, self.b))
        invalid = json.loads(self.row[ALLOC])
        invalid[0]["ad_variant_id"] = "unknown"
        self.assertTrue(validate({**self.row, ALLOC: json.dumps(invalid)}, self.b))

    def test_ad_cap_and_capacity(self):
        items = json.loads(self.row[ALLOC])
        next(x for x in items if x["ad_variant_id"] == "ad_12")["allocation_usd"] = 56
        self.assertTrue(validate(change(self.row, items, 180), self.b))
        self.b["limits"][0]["remaining_capacity"] = 1
        self.assertTrue(validate(self.row, self.b))
        result, _ = a.plan(self.b)
        self.assertEqual(money(parse(result))["ad_12", "scope_110"], 9)

    def test_shared_scope(self):
        b = a.build_case_evidence("case_16")
        row, _ = a.plan(b)
        items = json.loads(row[ALLOC])
        next(x for x in items if x["allocation_usd"] == 45)["allocation_usd"] += 1
        errors = validate(change(row, items, b["request"]["budget_usd"]), b)
        self.assertIn("shared scope cap", str(errors))

    def test_ineligible_and_pending(self):
        for key in ("scopes", "secondary", "outcomes"):
            b = a.build_case_evidence("case_01")
            for r in b[key]:
                if key == "scopes":
                    r["eligible"] = 0
                else:
                    r["status"] = "pending"
            self.assertTrue(validate(self.row, b))
            self.assertEqual(money(parse(a.plan(b)[0])), {})

    def test_secondary_and_missing(self):
        for r in self.b["secondary"]:
            r["numerator"] = r["denominator"]
        self.assertFalse(money(parse(a.plan(self.b)[0])))
        self.b["secondary"].clear()
        self.assertFalse(money(parse(a.plan(self.b)[0])))

    def test_repair_then_hold(self):
        broken = {**self.row, LEFT: "-1"}
        row, state = a.plan(self.b, broken)
        self.assertEqual((row, state), (self.row, "repaired"))
        with patch.object(a, "greedy", return_value=[dict(ad_variant_id="unknown",
                          scope={"scope_id": "unknown"}, allocation_usd=1)]):
            row, state = a.plan(self.b, broken)
        self.assertEqual(state, "hold")
        self.assertEqual(parse(row)[LEFT], D(self.b["request"]["budget_usd"]))
        self.assertFalse(validate(row, self.b))

    def test_indivisible(self):
        b = a.build_case_evidence("case_54")
        row, _ = a.plan(b)
        items = json.loads(row[ALLOC])
        self.assertEqual(len(items), 1)
        items[0]["allocation_usd"] -= 1
        self.assertTrue(validate(change(row, items, b["request"]["budget_usd"]), b))


if __name__ == "__main__":
    unittest.main()
