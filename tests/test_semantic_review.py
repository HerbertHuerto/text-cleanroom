"""Document comparator blind spots, not an automatic semantic judge."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/text-cleanroom/scripts"))
from check_text import compare_text


class ScopeReviewExamples(unittest.TestCase):
    def test_changed_meaning_can_pass_mechanical_checks(self):
        self.check_pairs(True)

    def test_faithful_variation_also_passes_mechanical_checks(self):
        self.check_pairs(False)

    def check_pairs(self, changed):
        pairs = json.loads((ROOT / "examples/semantic-review/pairs.json").read_text(encoding="utf-8"))
        selected = [p for p in pairs if p["expected_meaning_change"] is changed]
        self.assertEqual(len(selected), 6)
        for pair in selected:
            with self.subTest(case=pair["id"]):
                result = compare_text(pair["original"], pair["candidate"], [])
                self.assertEqual(result["status"], "no_heuristic_differences")
                self.assertEqual(result["semantic_equivalence"], "not_verified")
                self.assertEqual(result["watermark_status"], "not_verified")
