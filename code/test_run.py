"""Step 8 checkpoint and integrity tests. Run after code/main.py."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main


class RunTests(unittest.TestCase):
    def setUp(self):
        with (main.DATA/"marketing_requests.csv").open(encoding="utf-8-sig", newline="") as f:
            self.requests = list(csv.DictReader(f))

    def test_cache_dependencies(self):
        req = self.requests[0]
        b = main.review(main.build_case_evidence(req["case_id"]))
        initial = main.fingerprint(b, "original")
        for field in ("as_of", "budget_usd", "objective"):
            other = dict(b, request={**b["request"], field: "changed"})
            self.assertNotEqual(initial, main.fingerprint(other, "original"))
        self.assertNotEqual(initial, main.fingerprint(b, "updated"))

    def test_resume_and_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)
            req = self.requests[0]
            one, reused = main.checkpoint(req, "build", target)
            self.assertFalse(reused)
            two, reused = main.checkpoint(req, "build", target)
            self.assertTrue(reused)
            self.assertEqual(one["row"], two["row"])
            path = target/(req["case_id"]+".json")
            path.write_text("{", encoding="utf-8")
            repaired, reused = main.checkpoint(req, "build", target)
            self.assertFalse(reused)
            self.assertEqual(one["row"], repaired["row"])
            self.assertFalse(main.checkpoint(req, "changed", target)[1])

    def test_interrupted_write(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            original = main.checkpoint
            def interrupt(req, *args):
                if req == self.requests[3]:
                    raise KeyboardInterrupt()
                return original(req, *args)
            with patch.object(main, "ROOT", root), patch.object(main, "TRACES", root/"traces"), \
                    patch.object(main, "checkpoint", interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    main.run()
                self.assertFalse((root/"output.csv").exists())
                self.assertEqual(len(list((root/"traces").glob("*.json"))), 3)
                for req in self.requests[:3]:
                    self.assertTrue(original(req, main.version(), root/"traces")[1])

    def test_all_traces(self):
        traces = {p.stem for p in main.TRACES.glob("*.json")}
        self.assertEqual(traces, {r["case_id"] for r in self.requests})
        self.assertEqual(len(traces), 500)
        build = main.version()
        with (main.ROOT/"output.csv").open(encoding="utf-8", newline="") as f:
            for req, row in zip(self.requests, csv.DictReader(f, strict=True), strict=True):
                trace = json.loads((main.TRACES/(req["case_id"]+".json")).read_text(encoding="utf-8"))
                self.assertEqual(trace.pop("checksum"), main.digest(trace))
                self.assertEqual(trace["build"], build)
                self.assertEqual(trace["row"], row)
                self.assertEqual(trace["usage"]["api_calls"], 0)
                self.assertFalse(trace["validation_errors"])
                self.assertEqual(row["case_id"], req["case_id"])


if __name__ == "__main__":
    unittest.main()
