#!/usr/bin/env python3
"""Bind a recorded two-way review to exact bytes; never judge meaning automatically."""

import argparse
from datetime import datetime, timezone
import json
import re
import sys

from check_text import compare_text, read_text
from reconstruct import ledger_input, write_json
from route_policy import load_json, require_keys


def inputs(original_path, candidate_path, ledger_path, receipt_path):
    original, original_hash = read_text(original_path)
    candidate, candidate_hash = read_text(candidate_path)
    ledger, ledger_hash, _ = ledger_input(ledger_path, original, original_hash)
    receipt, receipt_hash = load_json(receipt_path)
    for field, expected in (("original_sha256", original_hash), ("candidate_sha256", candidate_hash),
                            ("ledger_sha256", ledger_hash)):
        if receipt.get(field) != expected:
            raise ValueError("generation/import receipt belongs to different input bytes")
    if receipt.get("status") != "candidate_requires_review":
        raise ValueError("a successful candidate receipt is required")
    return original, candidate, ledger, {
        "original_sha256": original_hash, "candidate_sha256": candidate_hash,
        "ledger_sha256": ledger_hash, "receipt_sha256": receipt_hash,
    }


def template(original_path, candidate_path, ledger_path, receipt_path):
    _, _, ledger, hashes = inputs(original_path, candidate_path, ledger_path, receipt_path)
    return {"schema_version": 1, **hashes, "reviewer": {"kind": "agent", "id": ""},
            "facts": [{"fact_id": f["id"], "verdict": "pending", "source_quote": "",
                       "candidate_quote": "", "notes": ""} for f in ledger["facts"]],
            "reverse_check": "pending", "unsupported_claims": []}


def verify(original_path, candidate_path, ledger_path, receipt_path, review_path):
    original, candidate, ledger, hashes = inputs(original_path, candidate_path, ledger_path, receipt_path)
    review, review_hash = load_json(review_path)
    require_keys(review, {"schema_version", *hashes, "reviewer", "facts", "reverse_check", "unsupported_claims"})
    if type(review["schema_version"]) is not int or review["schema_version"] != 1:
        raise ValueError("unsupported review schema")
    if any(review[k] != v for k, v in hashes.items()):
        raise ValueError("review belongs to different input bytes")
    reviewer = review["reviewer"]
    require_keys(reviewer, {"kind", "id"})
    if reviewer["kind"] not in ("human", "agent") or not isinstance(reviewer["id"], str):
        raise ValueError("invalid reviewer identity")
    facts, expected = review["facts"], {f["id"] for f in ledger["facts"]}
    ledger_facts = {f["id"]: f for f in ledger["facts"]}
    if not isinstance(facts, list) or len(facts) != len(expected):
        raise ValueError("review must cover exactly the ledger facts")
    seen, pending = set(), []
    for entry in facts:
        require_keys(entry, {"fact_id", "verdict", "source_quote", "candidate_quote", "notes"})
        if any(not isinstance(value, str) for value in entry.values()):
            raise ValueError("review fact fields must be strings")
        if entry["fact_id"] not in expected or entry["fact_id"] in seen:
            raise ValueError("unknown or duplicate reviewed fact")
        seen.add(entry["fact_id"])
        if entry["verdict"] not in ("pending", "supported", "missing", "contradicted", "uncertain"):
            raise ValueError("invalid review verdict")
        if entry["source_quote"] and entry["source_quote"] not in original:
            raise ValueError("review source quote is absent from original")
        if entry["source_quote"] and ledger["schema_version"] == 2:
            spans = ledger_facts[entry["fact_id"]]["source_spans"]
            if not any(entry["source_quote"] in original[span["start"]:span["end"]] for span in spans):
                raise ValueError("review source quote is outside the fact source anchors")
        if entry["candidate_quote"] and entry["candidate_quote"] not in candidate:
            raise ValueError("review candidate quote is absent from candidate")
        if (entry["verdict"] != "supported" or not entry["source_quote"].strip()
                or not entry["candidate_quote"].strip()):
            pending.append(entry["fact_id"])
    if review["reverse_check"] not in ("pending", "completed_no_unsupported_claims", "unsupported_claims_found"):
        raise ValueError("invalid reverse check")
    unsupported = review["unsupported_claims"]
    if not isinstance(unsupported, list) or not all(isinstance(s, str) and s.strip() for s in unsupported):
        raise ValueError("unsupported claims must be strings")
    integrity = compare_text(original, candidate, ledger["immutable"])
    complete = (not pending and reviewer["id"].strip() and not unsupported
                and review["reverse_check"] == "completed_no_unsupported_claims"
                and integrity["status"] == "no_heuristic_differences")
    return {"status": "review_record_complete" if complete else "requires_review", **hashes,
            "review_sha256": review_hash, "reviewer": reviewer, "unresolved_facts": pending,
            "reverse_check": review["reverse_check"], "unsupported_claims": unsupported,
            "integrity_status": integrity["status"], "checked_at": datetime.now(timezone.utc).isoformat(),
            "basis": "reviewer_assertions_and_exact_locators_not_automated_entailment",
            "reviewer_identity_authenticated": False, "semantic_equivalence": "not_independently_verified",
            "watermark_status": "not_verified"}


def validate_review_report(report, original_hash, candidate_hash):
    """Validate supplied report shape/completion, not its authenticity or semantics."""
    require_keys(report, {"status", "original_sha256", "candidate_sha256", "ledger_sha256", "receipt_sha256",
                          "review_sha256", "reviewer", "unresolved_facts", "reverse_check", "unsupported_claims",
                          "integrity_status", "checked_at", "basis", "reviewer_identity_authenticated",
                          "semantic_equivalence", "watermark_status"})
    if report["original_sha256"] != original_hash or report["candidate_sha256"] != candidate_hash:
        raise ValueError("review report belongs to different text bytes")
    for key in ("original_sha256", "candidate_sha256", "ledger_sha256", "receipt_sha256", "review_sha256"):
        if not isinstance(report[key], str) or not re.fullmatch(r"[a-f0-9]{64}", report[key]):
            raise ValueError("review report requires bound input hashes")
    require_keys(report["reviewer"], {"kind", "id"})
    if report["reviewer"]["kind"] not in ("human", "agent") or not isinstance(report["reviewer"]["id"], str):
        raise ValueError("review report requires reviewer attribution")
    if report["status"] not in ("review_record_complete", "requires_review"):
        raise ValueError("invalid review report status")
    complete = (report["reviewer"]["id"].strip() and report["unresolved_facts"] == []
                and report["unsupported_claims"] == [] and report["reverse_check"] == "completed_no_unsupported_claims"
                and report["integrity_status"] == "no_heuristic_differences")
    if report["status"] == "review_record_complete" and not complete:
        raise ValueError("review report completion contradicts its assertions")
    if (report["basis"] != "reviewer_assertions_and_exact_locators_not_automated_entailment"
            or report["reviewer_identity_authenticated"] is not False
            or report["semantic_equivalence"] != "not_independently_verified"
            or report["watermark_status"] != "not_verified"):
        raise ValueError("unsupported review report evidence claims")
    stamp = datetime.fromisoformat(report["checked_at"].replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("review report timestamp requires timezone")
    return report["status"] == "review_record_complete"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("template", "verify"):
        child = sub.add_parser(command)
        child.add_argument("original")
        child.add_argument("candidate")
        child.add_argument("--ledger", required=True)
        child.add_argument("--receipt", required=True)
        child.add_argument("--out", required=True)
        if command == "verify":
            child.add_argument("--review", required=True)
    args = parser.parse_args(argv)
    try:
        paths = (args.original, args.candidate, args.ledger, args.receipt)
        result = template(*paths) if args.command == "template" else verify(*paths, args.review)
        write_json(args.out, result)
    except Exception as exc:
        print(json.dumps({"status": "review_failed", "error_type": type(exc).__name__}), file=sys.stderr)
        return 2
    print(json.dumps({"status": "review_template_created" if args.command == "template" else result["status"],
                      "watermark_status": "not_verified"}))
    return 0 if args.command == "template" or result["status"] == "review_record_complete" else 1


if __name__ == "__main__":
    sys.exit(main())
