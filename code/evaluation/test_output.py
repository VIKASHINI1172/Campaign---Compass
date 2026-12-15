"""Negative tests for the Step 9 CSV validator."""
import csv
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.main import validate_output, runner
from evaluation.score_samples import FIELDS, LEFT, ALLOC


class OutputTests(unittest.TestCase):
    def test_mutations(self):
        with (runner.ROOT/"output.csv").open(encoding="utf-8", newline="") as src:
            rows = list(csv.DictReader(src))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.csv"
            for name in ("duplicate", "missing", "budget", "json", "header", "crlf"):
                with self.subTest(name=name):
                    data = [dict(r) for r in rows]
                    if name == "duplicate":
                        data[-1] = data[0]
                    if name == "missing":
                        data.pop()
                    if name == "budget":
                        data[0][LEFT] = "999999"
                    if name == "json":
                        data[0][ALLOC] = "{}"
                    with path.open("w", newline="", encoding="utf-8") as f:
                        out = csv.DictWriter(f, fieldnames=FIELDS[::-1] if name=="header" else FIELDS,
                                             lineterminator="\r\n" if name=="crlf" else "\n")
                        out.writeheader()
                        out.writerows(data)
                    with self.assertRaises(ValueError):
                        validate_output(path)


if __name__ == "__main__":
    unittest.main()
