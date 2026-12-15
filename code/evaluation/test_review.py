"""Challenge each review category with invalid evidence after a scored run."""
import csv
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"code"))
from data.retrieval import build_case_evidence
from evaluation.score_samples import parse, money, MET, REF, pair, ALLOC
from evaluation.review_checks import examine


class ReviewTests(unittest.TestCase):
    def test_contradictions(self):
        import re
        groups = set()
        with (ROOT/"output.csv").open(encoding="utf-8") as src:
            for row in csv.DictReader(src):
                text = row["rationale"]
                if not any(k in text for k in ("-outcome floor","Spanish audit bounds","concurrent client control")):
                    continue
                b = build_case_evidence(row["case_id"])
                p = parse(row)
                counts = {pair(m):m["qualifying_outcomes"] for m in p[MET] if pair(m) in money(p)}
                check = lambda t: examine(b,p,t,counts)[0]
                self.assertTrue(check(text))
                if "Spanish audit bounds" in text:
                    groups.add("audit")
                    self.assertFalse(check(text.replace("% to ","% to 99")))
                    d = next(x for x in b["deliveries"] if any(r["delivery_id"]==x["delivery_id"]
                             and r["metric"]==b["request"]["secondary_metric"] and r["status"]=="pending"
                             for r in b["secondary"]))
                    p[ALLOC][0]["ad_variant_id"] = d["ad_id"]
                    p[ALLOC][0]["scope"]["scope_id"] = d["scope_id"]
                elif "-outcome floor" in text:
                    groups.add("minimum")
                    counts[next(iter(counts))] = 0
                else:
                    groups.add("reference")
                    self.assertFalse(check(text.replace("interactions per impression","clicks")))
                    did = re.search(r"delivery_\d+",b["request"]["question"])[0]
                    p[REF] = [r for r in p[REF] if r["source_id"]!=did]
                self.assertFalse(check(text))
        self.assertEqual(groups,{"minimum","reference","audit"})


if __name__ == "__main__":
    unittest.main()
