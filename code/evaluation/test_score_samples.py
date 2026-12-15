"""Mutation tests against temporary copies of the worked plans."""
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import score_samples as sc


class ScoreTests(unittest.TestCase):
    def test_reference(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(sc.run(sc.DATA / "sample_output.csv"), 0)
        self.assertIn("Valid 37/37", output.getvalue())

    def test_bad_csv(self):
        rows = [v[0] for v in sc.read(sc.DATA / "sample_output.csv").values()]
        rows[0][sc.LEFT] = "14.99"
        rows[1][sc.REF] = "[]"
        rows[2][sc.COMP] = "{}"
        rows[3][sc.WHY] = "Alternate explanation"
        rows[4][sc.MET] = "[]"
        rows.append(rows[5])
        del rows[6]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "candidate.csv"
            with path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=sc.FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(sc.run(path), 1)
        for phrase in ("Valid 31/37", "case_01   PASS   FAIL", "missing metrics",
                       "unknown citations", "array of objects", "duplicate", "missing", "rationale"):
            self.assertIn(phrase, output.getvalue())

    def test_funding(self):
        row = sc.read(sc.DATA / "sample_output.csv")["case_01"][0]
        b = sc.build_case_evidence(row[sc.ID])
        p = sc.parse(row)
        p[sc.ALLOC][0]["allocation_usd"] += 1
        p[sc.LEFT] -= 1
        self.assertIn("ad cap", str(sc.constraints(p, b)))
        p[sc.ALLOC][0]["allocation_usd"] += 999
        self.assertIn("scope cap", str(sc.constraints(p, b)))
        for state in ("pending", "partial_window", "unavailable"):
            p = sc.parse(row)
            key = sc.pair(p[sc.ALLOC][0])
            sec = next(x["secondary"] for x in p[sc.MET] if sc.pair(x) == key)
            sec.update(status=state, value=None, meets_limit=None)
            self.assertIn("unsupported funding", str(sc.constraints(p, b)))
        p = sc.parse(row)
        p[sc.ALLOC][0]["ad_variant_id"] = "ad_13"
        self.assertIn("unsupported funding", str(sc.constraints(p, b)))
        p[sc.ALLOC][0]["ad_variant_id"] = "unknown"
        self.assertIn("ineligible", str(sc.constraints(p, b)))

    def test_schema(self):
        row = sc.read(sc.DATA / "sample_output.csv")["case_01"][0]
        for bad in ("[NaN]", "null", "[1]", "[{}]", "invalid"):
            with self.assertRaises((ValueError, KeyError)):
                sc.parse({**row, sc.ALLOC: bad})
        with self.assertRaises(ValueError):
            sc.parse({**row, sc.ALLOC: json.dumps(json.loads(row[sc.ALLOC]) * 2)})


if __name__ == "__main__":
    unittest.main()
