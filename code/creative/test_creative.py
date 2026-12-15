import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from creative.media import inventory, inspect
from creative.review import review
from creative.run import creative_plan, Budget, ALLOC, CRE, COMP, enrich
from data.retrieval import build_case_evidence
from optimization.allocator import plan


def results(case):
    return creative_plan(case, Budget(), [])[0]


class CreativeTests(unittest.TestCase):
    def test_inventory(self):
        stats = inventory()
        self.assertEqual(stats["types"], {".jpg": 60, ".mp4": 28})
        self.assertEqual(stats["distinct"], 84)
        self.assertEqual(stats["errors"], [])
        self.assertEqual(stats["reviewed"], 34)

    def test_original_playback(self):
        b = review(build_case_evidence("case_71"))
        found = {ad["ad_id"]: next(iter(ad["creative_reviews"].values()))
                 for ad in b["ads"] if ad.get("creative_reviews")}
        self.assertEqual([o["tag"] for o in found["ad_200"]["observations"]], ["training"])
        self.assertEqual([o["tag"] for o in found["ad_201"]["observations"]], ["fit"])
        output = results("case_71")
        self.assertEqual(json.loads(output[ALLOC])[0]["ad_variant_id"], "ad_200")
        self.assertNotIn("cups", output[COMP])
        self.assertIn("34160 ms", output[COMP])

    def test_missing_window(self):
        b = build_case_evidence("case_71")
        b["segments"] = []
        self.assertFalse(json.loads(plan(review(b))[0][ALLOC]))

    def test_creative_does_not_override_limit(self):
        self.assertEqual(json.loads(results("case_513")[ALLOC]), [])
        self.assertEqual(json.loads(results("case_101")[ALLOC])[0]["ad_variant_id"], "ad_102")

    def test_unreadable(self):
        with tempfile.TemporaryDirectory() as folder:
            broken = Path(folder)/"broken.jpg"
            broken.write_bytes(b"broken")
            self.assertIn("error", inspect(broken))
            b = build_case_evidence("case_101")
            for ad in b["ads"]:
                ad["media_files"] = [str(broken)]
            checked = review(b)
            result = enrich(checked, plan(checked)[0])
            self.assertIn("unreadable", result["rationale"])
            self.assertEqual(json.loads(result[ALLOC]), [])

    def test_engagement_only(self):
        b = build_case_evidence("case_236")
        before = plan(review(b))[0][ALLOC]
        for s in b["segments"]:
            s["cta_clicks"] = 0
        self.assertEqual(before, plan(review(b))[0][ALLOC])
        self.assertIn("pickup-time choices", results("case_236")[CRE])
        self.assertIn("3432 ms", results("case_01")[CRE])
        self.assertIn("5500 ms", results("case_34")[CRE])

    def test_gallery_and_silent_cut(self):
        self.assertEqual(json.loads(results("case_188")[ALLOC])[0]["ad_variant_id"], "ad_34")
        self.assertIn("Search Cadbury Secret Santa", results("case_237")[CRE])


if __name__ == "__main__":
    unittest.main()
