import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/text-cleanroom/scripts"))
import benchmark_pairs


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name, text in (("original.txt", "Original synthetic fixture"),
                           ("candidate.txt", "Reconstructed synthetic fixture"),
                           ("negative.txt", "Known synthetic negative fixture")):
            (self.root / name).write_text(text)
        self.hashes = {name: hashlib.sha256((self.root / name).read_bytes()).hexdigest()
                       for name in ("original.txt", "candidate.txt", "negative.txt")}
        self.measurements = {"schema_version": 1, "detector": {
            "name": "fixture-not-a-detector", "version": "test", "scope": "reference_known_key",
            "configuration_id": "fixture", "threshold": 3, "positive_when": "at_least", "minimum_tokens": 200},
            "pairs": [{"id": "P1", "original": "original.txt", "candidate": "candidate.txt",
                       "original_sha256": self.hashes["original.txt"], "candidate_sha256": self.hashes["candidate.txt"],
                       "original_score": 4, "candidate_score": 2, "original_tokens": 400, "candidate_tokens": 400}]}
        self.manifest = {"schema_version": 1, "runs": [{
            "id": "fixture-run", "strategy": "restructure", "language": "English", "domain": "fixture",
            "key_id": "public-fixture-id-not-secret", "tokenizer": "fixture-counts",
            "calibration_id": "fixture-no-production", "measurements": "measurements.json",
            "planned_pair_ids": ["P1"], "reviews": {"P1": None}, "failures": [],
            "negative_controls": [{"text": "negative.txt", "sha256": self.hashes["negative.txt"],
                                   "score": 1, "tokens": 400, "origin": "synthetic_test_fixture"}]}]}

    def summarize(self):
        (self.root / "measurements.json").write_text(json.dumps(self.measurements))
        path = self.root / "benchmark.json"
        path.write_text(json.dumps(self.manifest))
        return benchmark_pairs.summarize(path)

    def test_replays_scores_not_detector_and_reports_uncertainty(self):
        result = self.summarize()
        row = result["runs"][0]
        self.assertFalse(result["network_called"])
        self.assertEqual(row["transition_fraction"], 1)
        self.assertLess(row["transition_wilson_95"][0], 0.3)
        self.assertEqual(row["complete_review_records"], 0)
        self.assertEqual(row["reviewed_detected_to_not_detected_pairs"], 0)
        self.assertIsNone(row["observed_fpr"])
        self.assertIsNone(row["fpr_wilson_95"])
        self.assertEqual(row["fixture_control_statistics"]["positive_fraction"], 0)
        self.assertEqual(result["production_textgrain_removal"], "not_established")

    def test_unmeasured_and_short_baselines_never_become_success(self):
        self.measurements["pairs"][0]["original_score"] = 1
        row = self.summarize()["runs"][0]
        self.assertIsNone(row["transition_fraction"])
        self.assertIsNone(row["transition_wilson_95"])
        self.measurements["pairs"][0].update(original_score=4, candidate_tokens=10)
        self.assertEqual(self.summarize()["runs"][0]["transition_fraction"], 0)

    def test_missing_planned_pair_and_missing_review_declaration_rejected(self):
        self.manifest["runs"][0]["planned_pair_ids"].append("hidden-failure")
        with self.assertRaises(ValueError):
            self.summarize()
        self.manifest["runs"][0]["planned_pair_ids"] = ["P1"]
        self.manifest["runs"][0]["reviews"] = {}
        with self.assertRaises(ValueError):
            self.summarize()

    def test_unmarked_controls_are_required_and_bound_to_bytes(self):
        control = self.manifest["runs"][0]["negative_controls"][0]
        control["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.summarize()
        self.manifest["runs"][0]["negative_controls"] = []
        with self.assertRaises(ValueError):
            self.summarize()

    def test_control_duplicates_and_invented_origin_rejected(self):
        control = self.manifest["runs"][0]["negative_controls"][0]
        self.manifest["runs"][0]["negative_controls"].append(copy.deepcopy(control))
        with self.assertRaises(ValueError):
            self.summarize()
        self.manifest["runs"][0]["negative_controls"] = [{**control, "origin": "api_off_means_human"}]
        with self.assertRaises(ValueError):
            self.summarize()

    def test_reviews_are_separate_and_changed_bytes_rejected(self):
        review = {"status": "review_record_complete", "original_sha256": self.hashes["original.txt"],
                  "candidate_sha256": self.hashes["candidate.txt"], "ledger_sha256": "1" * 64,
                  "receipt_sha256": "2" * 64, "review_sha256": "3" * 64,
                  "reviewer": {"kind": "agent", "id": "synthetic-unit-fixture"}, "unresolved_facts": [],
                  "reverse_check": "completed_no_unsupported_claims", "unsupported_claims": [],
                  "integrity_status": "no_heuristic_differences", "checked_at": "2026-12-05T00:00:00Z",
                  "basis": "reviewer_assertions_and_exact_locators_not_automated_entailment",
                  "reviewer_identity_authenticated": False, "semantic_equivalence": "not_independently_verified",
                  "watermark_status": "not_verified"}
        path = self.root / "review-report.json"
        path.write_text(json.dumps(review))
        self.manifest["runs"][0]["reviews"]["P1"] = {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        complete = self.summarize()["runs"][0]
        self.assertEqual(complete["reviewed_detected_to_not_detected_pairs"], 1)
        self.assertEqual(complete["outcomes"][0]["review_report_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        path.write_text(json.dumps({**review, "candidate_sha256": "0" * 64}))
        with self.assertRaises(ValueError):
            self.summarize()

    def test_keys_and_strategies_not_silently_pooled(self):
        other = copy.deepcopy(self.manifest["runs"][0])
        other.update(id="second-fixture", key_id="another-fixture-key", strategy="explain")
        self.manifest["runs"].append(other)
        result = self.summarize()
        self.assertEqual(len(result["runs"]), 2)
        self.assertIn("none", result["pooling"])

    def test_repeated_originals_cannot_inflate_independent_denominator(self):
        self.measurements["pairs"].append({**self.measurements["pairs"][0], "id": "P2"})
        self.manifest["runs"][0]["planned_pair_ids"].append("P2")
        self.manifest["runs"][0]["reviews"]["P2"] = None
        with self.assertRaisesRegex(ValueError, "distinct original documents"):
            self.summarize()

    def test_short_candidate_stays_in_full_baseline_denominator(self):
        other = self.root / "second-original.txt"
        other.write_text("Different original fixture")
        self.measurements["pairs"].append({**self.measurements["pairs"][0], "id": "P2",
                                          "original": other.name, "original_sha256": hashlib.sha256(other.read_bytes()).hexdigest(),
                                          "candidate_tokens": 10})
        self.manifest["runs"][0]["planned_pair_ids"].append("P2")
        self.manifest["runs"][0]["reviews"]["P2"] = None
        row = self.summarize()["runs"][0]
        self.assertEqual(row["eligible_detected_baselines"], 2)
        self.assertEqual(row["scorable_transition_fraction"], 1)
        self.assertEqual(row["transition_fraction"], 0.5)

    def test_refused_case_and_all_failures_remain_replayable(self):
        run = self.manifest["runs"][0]
        run["failures"] = [{"id": "P1", "original": "original.txt", "original_sha256": self.hashes["original.txt"],
                            "original_score": 4, "original_tokens": 400, "reason": "refused"}]
        self.measurements["pairs"] = []
        row = self.summarize()["runs"][0]
        self.assertEqual(row["unscored_failures"], 1)
        self.assertEqual(row["transition_fraction"], 0)
        self.assertIsNone(row["scorable_transition_fraction"])
        run["failures"][0]["original_tokens"] = None
        row = self.summarize()["runs"][0]
        self.assertEqual(row["unknown_baseline_failures"], 1)
        self.assertIsNone(row["transition_fraction"])
        run["failures"][0]["original_score"] = None
        row = self.summarize()["runs"][0]
        self.assertEqual(row["unknown_baseline_failures"], 1)
        self.assertIsNone(row["transition_fraction"])

    def test_fixtures_do_not_change_measured_control_statistics(self):
        real_control = self.root / "real-control.txt"
        real_control.write_text("Unit fixture exercising the measured-control path, not real measurement")
        controls = self.manifest["runs"][0]["negative_controls"]
        controls[0]["score"] = 4
        controls.append({"text": real_control.name, "sha256": hashlib.sha256(real_control.read_bytes()).hexdigest(),
                         "score": 1, "tokens": 400, "origin": "known_unmarked_reference"})
        row = self.summarize()["runs"][0]
        self.assertEqual(row["observed_fpr"], 0)
        self.assertEqual(row["eligible_negative_controls"], 1)
        self.assertEqual(row["fixture_control_statistics"]["positive_fraction"], 1)
        self.assertEqual(row["negative_control_origins"]["synthetic_test_fixture"], 1)

    def test_bare_completion_status_cannot_count_as_attributed_review(self):
        path = self.root / "bare-review.json"
        path.write_text(json.dumps({"status": "review_record_complete", "original_sha256": self.hashes["original.txt"],
                                    "candidate_sha256": self.hashes["candidate.txt"]}))
        self.manifest["runs"][0]["reviews"]["P1"] = {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        with self.assertRaises(ValueError):
            self.summarize()

    def test_unscored_existing_candidate_keeps_fidelity_without_invented_score(self):
        run = self.manifest["runs"][0]
        run["failures"] = [{"id": "P1", "original": "original.txt", "original_sha256": self.hashes["original.txt"],
                            "original_score": 4, "original_tokens": 400, "reason": "detector_unavailable",
                            "candidate": "candidate.txt", "candidate_sha256": self.hashes["candidate.txt"],
                            "candidate_tokens": None}]
        self.measurements["pairs"] = []
        review = {"status": "review_record_complete", "original_sha256": self.hashes["original.txt"],
                  "candidate_sha256": self.hashes["candidate.txt"], "ledger_sha256": "1" * 64,
                  "receipt_sha256": "2" * 64, "review_sha256": "3" * 64,
                  "reviewer": {"kind": "agent", "id": "synthetic-unit-fixture"}, "unresolved_facts": [],
                  "reverse_check": "completed_no_unsupported_claims", "unsupported_claims": [],
                  "integrity_status": "no_heuristic_differences", "checked_at": "2026-12-05T00:00:00Z",
                  "basis": "reviewer_assertions_and_exact_locators_not_automated_entailment",
                  "reviewer_identity_authenticated": False, "semantic_equivalence": "not_independently_verified",
                  "watermark_status": "not_verified"}
        (self.root / "unscored-review.json").write_text(json.dumps(review))
        run["reviews"]["P1"] = {"path": "unscored-review.json", "sha256": hashlib.sha256((self.root / "unscored-review.json").read_bytes()).hexdigest()}
        row = self.summarize()["runs"][0]
        self.assertEqual(row["complete_review_records"], 1)
        self.assertEqual(row["scorable_baseline_detected_pairs"], 0)
        self.assertEqual(row["reviewed_detected_to_not_detected_pairs"], 0)
        self.assertIsNone(row["outcomes"][0]["candidate_score"])
        run["failures"][0].update(candidate_score=2, reason="tokenizer_unavailable")
        partial = self.summarize()["runs"][0]
        self.assertEqual(partial["outcomes"][0]["candidate_score"], 2)
        self.assertIsNone(partial["outcomes"][0]["candidate_tokens"])
        self.assertEqual(partial["complete_review_records"], 1)
        self.assertEqual(partial["scorable_baseline_detected_pairs"], 0)
        run["failures"][0]["candidate_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.summarize()

    def test_missing_control_scores_or_counts_are_explicit_not_fabricated(self):
        control = self.manifest["runs"][0]["negative_controls"][0]
        control.update(score=None, tokens=None, origin="known_unmarked_reference")
        row = self.summarize()["runs"][0]
        self.assertIsNone(row["observed_fpr"])
        self.assertEqual(row["unscored_controls"], 1)
        self.assertEqual(row["unknown_length_controls"], 1)
        self.assertIsNone(row["negative_control_outcomes"][0]["score"])
        self.assertIsNone(row["negative_control_outcomes"][0]["tokens"])
        control.update(score=1, tokens=None)
        partial = self.summarize()["runs"][0]["negative_control_outcomes"][0]
        self.assertEqual(partial["score"], 1)
        self.assertEqual(partial["outcome"], "length_unavailable")
        control.update(score=None, tokens=0)
        partial = self.summarize()["runs"][0]["negative_control_outcomes"][0]
        self.assertEqual(partial["tokens"], 0)
        control["score"] = float("nan")
        with self.assertRaises(ValueError):
            self.summarize()

    def test_empty_failed_candidate_keeps_known_zero_token_measurement(self):
        (self.root / "empty.txt").write_bytes(b"")
        run = self.manifest["runs"][0]
        run["failures"] = [{"id": "P1", "original": "original.txt", "original_sha256": self.hashes["original.txt"],
                            "original_score": 4, "original_tokens": 400, "reason": "generation_failed",
                            "candidate": "empty.txt", "candidate_sha256": hashlib.sha256(b"").hexdigest(),
                            "candidate_tokens": 0}]
        self.measurements["pairs"] = []
        row = self.summarize()["runs"][0]
        self.assertEqual(row["eligible_detected_baselines"], 1)
        self.assertEqual(row["transition_fraction"], 0)
        self.assertEqual(row["outcomes"][0]["candidate_tokens"], 0)

    def test_at_most_direction_and_no_eligible_negative_controls(self):
        self.measurements["detector"].update(positive_when="at_most", threshold=0.01)
        self.measurements["pairs"][0].update(original_score=0.001, candidate_score=0.1)
        self.manifest["runs"][0]["negative_controls"][0].update(score=0.001, tokens=10)
        row = self.summarize()["runs"][0]
        self.assertEqual(row["transition_fraction"], 1)
        self.assertIsNone(row["observed_fpr"])
        self.manifest["runs"][0]["negative_controls"][0].update(tokens=400, origin="known_unmarked_reference")
        self.assertEqual(self.summarize()["runs"][0]["observed_fpr"], 1)


if __name__ == "__main__":
    unittest.main()
