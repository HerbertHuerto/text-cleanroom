import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/text-cleanroom/scripts"
sys.path.insert(0, str(SCRIPTS))
import diagnostics
import local_reconstruct
import reconstruct
import review_candidate


class LocalWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.original = self.root / "original.md"
        self.text = "Ada may pay EUR20 only after approval. Ben owes EUR10."
        self.original.write_bytes(self.text.encode())
        self.ledger_path = self.root / "ledger.json"
        self.ledger = {"schema_version": 2, "original_sha256": hashlib.sha256(self.text.encode()).hexdigest(),
                       "language": "English", "tone": "neutral", "immutable": ["Ada", "Ben", "EUR20", "EUR10"],
                       "facts": [
                           {"id": "F1", "subject": "Ada", "relation": "pay", "object": "EUR20",
                            "conditions": ["only after approval"], "polarity": "positive", "modality": "possible",
                            "source_spans": [{"start": 0, "end": self.text.index(".") + 1}]},
                           {"id": "F2", "subject": "Ben", "relation": "owes", "object": "EUR10", "conditions": [],
                            "polarity": "positive", "modality": "asserted",
                            "source_spans": [{"start": self.text.index("Ben"), "end": len(self.text)}]}]}
        self.save_ledger()
        _, _, payload, _ = local_reconstruct.prepare(self.original, self.ledger_path)
        markers = {x["text"]: x["placeholder"] for x in payload["immutable_islands"]}
        first = f"Only after approval may {markers['Ada']} pay {markers['EUR20']}."
        second = f"{markers['Ben']} owes {markers['EUR10']}."
        self.result = {"candidate": first + " " + second,
                       "fact_map": [{"fact_id": "F1", "candidate_quote": first},
                                    {"fact_id": "F2", "candidate_quote": second}]}
        self.result_path = self.root / "result.json"
        self.result_path.write_text(json.dumps(self.result))
        self.out = self.root / "run"

    def save_ledger(self):
        self.ledger_path.write_text(json.dumps(self.ledger))

    def run_local(self):
        return local_reconstruct.import_result(self.original, self.ledger_path, self.result_path,
                                              self.out, "host_model_unverified", "test-label-not-authenticated")

    def review_paths(self):
        return self.original, self.out / "candidate.md", self.ledger_path, self.out / "receipt.json"

    def completed_review(self):
        review = review_candidate.template(*self.review_paths())
        review["reviewer"] = {"kind": "agent", "id": "unit-test-reviewer-not-human"}
        review["reverse_check"] = "completed_no_unsupported_claims"
        candidate = (self.out / "candidate.md").read_text()
        for item, fact in zip(review["facts"], self.ledger["facts"]):
            span = fact["source_spans"][0]
            item.update(verdict="supported", source_quote=self.text[span["start"]:span["end"]],
                        candidate_quote=candidate, notes="Synthetic fixture assertion, not an actual semantic evaluation.")
        return review

    def test_prepare_requires_no_key_network_or_route_file(self):
        with mock.patch.object(reconstruct.http.client, "HTTPSConnection", side_effect=AssertionError("network")), \
                mock.patch.dict("os.environ", {}, clear=True):
            _, _, payload, prepared = local_reconstruct.prepare(self.original, self.ledger_path)
        self.assertFalse(prepared["network_called"])
        self.assertEqual(prepared["status"], "prepared_only")
        self.assertNotIn("source_spans", payload["facts"][0])
        self.assertEqual(payload["facts"][0]["conditions"], ["only after approval"])
        self.assertFalse(self.out.exists())

    def test_structured_ledger_is_also_supported_by_checked_runner(self):
        ledger, _, payload = reconstruct.ledger_input(self.ledger_path, self.text, self.ledger["original_sha256"])
        self.assertEqual(ledger["schema_version"], 2)
        self.assertEqual(payload["facts"][1]["subject"], "Ben")
        self.assertEqual(payload["facts"][1]["object"], "EUR10")

    def test_checked_api_execution_accepts_v2_without_changing_route_contract(self):
        from datetime import datetime, timezone
        evidence = {"schema_version": 1, "organization": "org-fixture", "project": "proj_fixture",
                    "observed_at": datetime.now(timezone.utc).isoformat(), "observer": "synthetic-test-fixture",
                    "organization_watermarking": False, "project_watermarking": "inherit",
                    "organization_settings_url": "https://platform.openai.com/settings/organization/data-controls/text-provenance",
                    "project_settings_url": "https://platform.openai.com/settings/proj_fixture/text-provenance"}
        evidence_path = self.root / "evidence.json"
        evidence_path.write_text(json.dumps(evidence))
        route = {"schema_version": 1, "provider": "openai_platform", "model": "fixture-model",
                 "organization": "org-fixture", "project": "proj_fixture", "credential_env": "TC_TEST_ONLY_KEY",
                 "evidence_file": "evidence.json", "evidence_sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest()}
        route_path = self.root / "route.json"
        route_path.write_text(json.dumps(route))
        response = {"status": "completed", "model": "fixture-model", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(self.result)}]}]}
        with mock.patch.dict("os.environ", {"TC_TEST_ONLY_KEY": "sk-proj-placeholder-not-real"}), \
                mock.patch.object(reconstruct, "api_call", return_value=(response, {})) as call:
            receipt = reconstruct.run(self.original, self.ledger_path, route_path, self.out)
        self.assertEqual(call.call_count, 1)
        self.assertNotIn("source_spans", call.call_args.args[1]["facts"][0])
        self.assertEqual(receipt["provider"], "openai_platform")
        self.assertEqual(receipt["watermark_status"], "not_verified")

    def test_invalid_source_spans_modality_and_conditions_rejected(self):
        baseline = copy.deepcopy(self.ledger)
        mutations = [("source_spans", []), ("source_spans", [{"start": True, "end": 10}]),
                     ("source_spans", [{"start": 0, "end": 1000}]), ("modality", "certainly-possible"),
                     ("polarity", "maybe"), ("conditions", "after approval"), ("conditions", [""])]
        for field, value in mutations:
            self.ledger = copy.deepcopy(baseline)
            self.ledger["facts"][0][field] = value
            self.save_ledger()
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                local_reconstruct.prepare(self.original, self.ledger_path)

    def test_local_import_preserves_exact_fragments_without_claiming_route(self):
        with mock.patch.object(reconstruct.http.client, "HTTPSConnection", side_effect=AssertionError("network")):
            receipt = self.run_local()
        self.assertEqual((self.out / "candidate.md").read_text(), "Only after approval may Ada pay EUR20. Ben owes EUR10.")
        self.assertFalse(receipt["generation_route_verified"])
        self.assertFalse(receipt["request_use_verified"])
        self.assertFalse(receipt["model_identity_verified"])
        self.assertEqual(receipt["settings_basis"], "not_observed")
        self.assertEqual(receipt["watermark_status"], "not_verified")
        self.assertEqual(self.original.read_text(), self.text)

    def test_import_never_overwrites_or_falls_back(self):
        self.out.mkdir()
        (self.out / "keep.txt").write_text("keep")
        with self.assertRaises(FileExistsError):
            self.run_local()
        self.assertEqual((self.out / "keep.txt").read_text(), "keep")

    def test_missing_placeholder_fails_before_output(self):
        self.result["candidate"] = "No immutable fragments"
        self.result["fact_map"] = [{"fact_id": "F1", "candidate_quote": "No"}, {"fact_id": "F2", "candidate_quote": "No"}]
        self.result_path.write_text(json.dumps(self.result))
        with self.assertRaises(ValueError):
            self.run_local()
        self.assertFalse(self.out.exists())

    def test_route_cannot_be_mislabeled_as_checked(self):
        with self.assertRaises(ValueError):
            local_reconstruct.import_result(self.original, self.ledger_path, self.result_path,
                                            self.out, "openai_platform", "model")

    def test_review_template_is_pending_not_approval(self):
        self.run_local()
        review = review_candidate.template(*self.review_paths())
        path = self.root / "review.json"
        path.write_text(json.dumps(review))
        result = review_candidate.verify(*self.review_paths(), path)
        self.assertEqual(result["status"], "requires_review")
        self.assertEqual(result["unresolved_facts"], ["F1", "F2"])

    def test_completed_review_still_does_not_certify_meaning_or_watermark(self):
        self.run_local()
        path = self.root / "review.json"
        path.write_text(json.dumps(self.completed_review()))
        result = review_candidate.verify(*self.review_paths(), path)
        self.assertEqual(result["status"], "review_record_complete")
        self.assertEqual(result["semantic_equivalence"], "not_independently_verified")
        self.assertEqual(result["watermark_status"], "not_verified")
        self.assertFalse(result["reviewer_identity_authenticated"])

    def test_review_rejects_changed_candidate_ledger_receipt_or_review_hash(self):
        self.run_local()
        review = self.completed_review()
        path = self.root / "review.json"
        path.write_text(json.dumps({**review, "candidate_sha256": "0" * 64}))
        with self.assertRaises(ValueError):
            review_candidate.verify(*self.review_paths(), path)
        path.write_text(json.dumps(review))
        candidate = self.out / "candidate.md"
        candidate.write_text(candidate.read_text() + " Changed.")
        with self.assertRaises(ValueError):
            review_candidate.verify(*self.review_paths(), path)

    def test_review_rejects_missing_facts_and_invented_quotes(self):
        self.run_local()
        baseline = self.completed_review()
        for mutation in ("missing", "quote"):
            review = copy.deepcopy(baseline)
            if mutation == "missing":
                review["facts"].pop()
            else:
                review["facts"][0]["source_quote"] = "Invented source"
            path = self.root / "review.json"
            path.write_text(json.dumps(review))
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                review_candidate.verify(*self.review_paths(), path)

    def test_source_quote_must_be_inside_its_v2_fact_anchors(self):
        self.run_local()
        review = self.completed_review()
        review["facts"][0]["source_quote"] = "Ben owes EUR10."
        path = self.root / "review.json"
        path.write_text(json.dumps(review))
        with self.assertRaisesRegex(ValueError, "outside the fact source anchors"):
            review_candidate.verify(*self.review_paths(), path)

    def test_reverse_check_and_unsupported_claims_block_completion(self):
        self.run_local()
        baseline = self.completed_review()
        for field, value in (("reverse_check", "pending"), ("unsupported_claims", ["An invented claim"])):
            path = self.root / "review.json"
            path.write_text(json.dumps({**baseline, field: value}))
            self.assertEqual(review_candidate.verify(*self.review_paths(), path)["status"], "requires_review")

    def test_local_cli_prepare_and_import_exit_codes_are_explicit(self):
        common = [sys.executable, str(SCRIPTS / "local_reconstruct.py")]
        prepare = subprocess.run(common + ["prepare", str(self.original), "--ledger", str(self.ledger_path),
                                          "--out", str(self.root / "prepared")], capture_output=True, text=True)
        self.assertEqual(prepare.returncode, 0, prepare.stderr)
        self.assertFalse(json.loads(prepare.stdout)["network_called"])
        imported = subprocess.run(common + ["import", str(self.original), "--ledger", str(self.ledger_path),
                                           "--result", str(self.result_path), "--out", str(self.out),
                                           "--generation-route", "host_model_unverified", "--model-label", "fixture"],
                                  capture_output=True, text=True)
        self.assertEqual(imported.returncode, 1, imported.stderr)
        self.assertEqual(json.loads(imported.stdout)["status"], "candidate_requires_review")

    def test_published_offline_example_imports_without_credentials(self):
        example = SCRIPTS.parents[2] / "examples/offline-reconstruction"
        result = local_reconstruct.import_result(example / "original.md", example / "ledger.json",
                                                example / "manual-result.json", self.out,
                                                "supplied_candidate_unverified", "manual-example")
        self.assertFalse(result["network_called"])
        self.assertEqual((self.out / "candidate.md").read_text(),
                         "Only after approval may Ada pay EUR20. Ben owes EUR10.\n")

    def test_integrity_violation_blocks_even_a_completed_review_assertion(self):
        self.result = {"candidate": self.result["candidate"].replace("Only after approval may", "May") + " Extra 999.",
                       "fact_map": [{"fact_id": "F1", "candidate_quote": "May"},
                                    {"fact_id": "F2", "candidate_quote": "May"}]}
        self.result_path.write_text(json.dumps(self.result))
        self.run_local()
        path = self.root / "review.json"
        path.write_text(json.dumps(self.completed_review()))
        result = review_candidate.verify(*self.review_paths(), path)
        self.assertEqual(result["integrity_status"], "requires_review")
        self.assertEqual(result["status"], "requires_review")

    def test_diagnostics_do_not_echo_arbitrary_exception_or_secret(self):
        result = diagnostics.safe_diagnostic(ValueError("sk-proj-secret-not-real /private/path"))
        self.assertNotIn("secret", json.dumps(result))
        result = diagnostics.safe_diagnostic(ValueError("selected project API credential is unavailable or unsupported"))
        self.assertEqual(result["error_code"], "missing_project_api_credential")
        self.assertIn("unverified local", result["remediation"])


if __name__ == "__main__":
    unittest.main()
