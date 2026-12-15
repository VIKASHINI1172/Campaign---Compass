import csv
import json
from pathlib import Path
import re
import sys
import unittest
from decimal import Decimal as D

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent.rationale import explain, prepare, plan, build_case_evidence, DATA, parse, COMP, CRE, LEFT, ALLOC, MET
from agent.model import Budget, fallback, MODEL, MAX_OUTPUT
from evaluation.score_samples import constraints


def setup_case(case):
    b = build_case_evidence(case)
    return b, plan(b)[0]


def response(d):
    return dict(usage=dict(prompt_tokens=1000, completion_tokens=100),
                choices=[dict(finish_reason="stop", message=dict(content=json.dumps(d)))])


class WritingTests(unittest.TestCase):
    def setUp(self):
        self.b, self.row = setup_case("case_01")
        self.facts = prepare(self.b, parse(self.row))[0]
        self.good = fallback(self.facts).model_dump()
        self.log = []

    def invoke(self, function, budget=None):
        return explain(self.b, self.row, budget or Budget(), self.log, "mock", transport=function)

    def test_all_samples(self):
        total = proposed = analyzed = 0
        with (DATA / "sample_marketing_requests.csv").open(encoding="utf-8-sig", newline="") as f:
            for req in csv.DictReader(f):
                b, row = setup_case(req["case_id"])
                output = explain(b, row, Budget(), self.log)
                self.assertEqual([row[k] for k in (ALLOC, MET, LEFT)], [output[k] for k in (ALLOC, MET, LEFT)])
                parsed = parse(output)
                self.assertEqual(constraints(parsed, b), [])
                known = {x["source_id"] for x in parsed["evidence_refs_json"]}
                self.assertTrue(set(re.findall(r"[A-Za-z-]+_\d+", output["rationale"])) <= known)
                for t in parsed[COMP]:
                    if t["status"] == "proposed":
                        proposed += 1
                        self.assertIn(req["secondary_metric"], t["decision_rule"])
                        self.assertIn(req["objective"].replace("_", " "), t["decision_rule"])
                        self.assertTrue(t["location"] and t["varied"] and t["held_fixed"])
                    else:
                        analyzed += 1
                        for arm in t["arms"]:
                            self.assertIn(arm, t["finding"])
                total += 1
        self.assertEqual((total, proposed, analyzed), (37, 7, 2))
        self.assertEqual(sum(e["calls"] for e in self.log), 0)

    def test_accepted(self):
        def mock(body, key):
            data = json.loads(body)
            self.assertEqual(data["temperature"], 0)
            self.assertEqual(data["model"], MODEL)
            self.assertEqual(data["max_completion_tokens"], MAX_OUTPUT)
            self.assertTrue(data["response_format"]["json_schema"]["strict"])
            return response(dict(self.good, action="For this rollout, {action}"))
        result = self.invoke(mock)
        self.assertTrue(result["rationale"].startswith("For this rollout, book"))
        self.assertEqual(self.log[0]["status"], "accepted")
        self.assertEqual(self.log[0]["input_tokens"], 1000)

    def test_reject_then_retry(self):
        for field, text in [("risk", "ad_999"), ("action", "Spend $999"), ("why", "Invented effect"),
                            ("test_change", "Promote ad_99"), ("allocations_json", [])]:
            self.log.clear()
            replies = iter([response(dict(self.good, **{field: text})), response(self.good)])
            result = self.invoke(lambda *_: next(replies))
            self.assertEqual(len(self.log), 2)
            self.assertEqual(self.log[-1]["status"], "accepted")
            self.assertEqual(result[ALLOC], self.row[ALLOC])
            self.assertNotIn("999", result["rationale"])

    def test_failure(self):
        def outage(*args):
            raise TimeoutError("private error detail")
        self.assertEqual(self.invoke(outage), explain(self.b, self.row, Budget(), []))
        self.assertEqual(len(self.log), 2)
        self.assertNotIn("private error", str(self.log))

    def test_caps(self):
        for budget in (Budget(tokens=1), Budget(usd=D("0"))):
            self.invoke(lambda *_: self.fail("unexpected call"), budget)
            self.assertEqual(self.log[-1]["status"], "cap")
        budget = Budget()
        self.log.clear()
        self.invoke(lambda *_: response(self.good), budget)
        first = self.log[0]
        limit = Budget(tokens=first["reserved_input"]+MAX_OUTPUT, usd=D(first["reserved_usd"]))
        self.invoke(lambda *_: response({}), limit)
        self.assertEqual(self.log[-1]["status"], "cap")
        self.assertEqual((limit.tokens, limit.usd), (0, 0))

    def test_quote_arithmetic(self):
        for case, cost, fit in [("case_636", 50, True), ("case_637", 50, False),
                                ("case_50", 50, True), ("case_138", 46, True), ("case_433", 22, True)]:
            b, row = setup_case(case)
            result = parse(explain(b, row, Budget(), []))
            t = result[COMP][-1]
            self.assertEqual(t["estimated_cost_usd"], cost)
            self.assertEqual(t["fits_budget"], fit)
            self.assertEqual(t["available_for_test_usd"], result[LEFT])
            if case in ("case_50", "case_138", "case_433"):
                self.assertTrue(t["fits_deadline"])
                self.assertEqual(t["result_on"], t["deadline"])
            if case == "case_433":
                self.assertFalse(t["alternatives"][0]["fits_deadline"])

    def test_invalid_plan(self):
        with self.assertRaises(ValueError):
            explain(self.b, {**self.row, LEFT: "-1"}, Budget(), self.log)
        self.assertFalse(self.log)


if __name__ == "__main__":
    unittest.main()
