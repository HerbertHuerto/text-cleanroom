#!/usr/bin/env python3
"""Prepare/import a reconstruction offline, with explicitly UNVERIFIED routing."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from check_text import compare_text, read_text
from islands import restore_result
from ledger_contract import fact_text
from reconstruct import INSTRUCTIONS, STRATEGIES, ledger_input, validate_result, write_json, write_private
from route_policy import digest, load_json
from transformation import compare_wording

ROUTES = ("host_model_unverified", "external_model_unverified", "supplied_candidate_unverified")


def prepare(original_path, ledger_path, strategy="restructure"):
    original, original_hash = read_text(original_path)
    ledger, ledger_hash, payload = ledger_input(ledger_path, original, original_hash, strategy)
    request = {"instructions": INSTRUCTIONS, "input": payload}
    return original, ledger, payload, {
        "status": "prepared_only", "network_called": False,
        "original_sha256": original_hash, "ledger_sha256": ledger_hash,
        "strategy": strategy, "request": request,
        "request_sha256": digest(json.dumps(request, ensure_ascii=True).encode()),
        "ledger_wording": compare_wording(original, "\n".join(fact_text(f) for f in ledger["facts"]),
                                         ledger["immutable"]),
        "watermark_status": "not_verified",
    }


def import_result(original_path, ledger_path, result_path, output_dir, route, model, strategy="restructure"):
    if route not in ROUTES or not isinstance(model, str) or not model.strip() or len(model) > 128:
        raise ValueError("explicit unverified route and model label are required")
    original, ledger, payload, prepared = prepare(original_path, ledger_path, strategy)
    result, result_hash = load_json(result_path)
    candidate, mapping = validate_result(result, ledger)
    candidate, mapping = restore_result(candidate, mapping, payload["immutable_islands"])
    integrity = compare_text(original, candidate, ledger["immutable"])
    wording = compare_wording(original, candidate, ledger["immutable"])
    out = Path(output_dir)
    out.mkdir(mode=0o700)  # Exclusive; never overwrite another run or its original.
    try:
        write_private(out / "candidate.md", candidate.encode("utf-8"))
        write_json(out / "integrity.json", integrity)
        write_json(out / "transformation.json", wording)
        write_json(out / "ledger-wording.json", prepared["ledger_wording"])
        write_json(out / "fact-map.json", {"basis": "supplied_locators_not_semantic_verification", "facts": mapping})
        receipt = {
            "status": "candidate_requires_review", "network_called": False,
            "provider": route, "model_reported": model, "model_identity_verified": False,
            "settings_basis": "not_observed", "generation_route_verified": False,
            "request_use_verified": False, "request_sha256": prepared["request_sha256"],
            "original_sha256": prepared["original_sha256"], "ledger_sha256": prepared["ledger_sha256"],
            "result_sha256": result_hash, "candidate_sha256": digest(candidate.encode("utf-8")),
            "imported_at": datetime.now(timezone.utc).isoformat(), "strategy": strategy,
            "semantic_check": "not_performed", "watermark_status": "not_verified",
            "immutable_handling": "local_exact_reinsertion", "fallback_attempted": False,
        }
        write_json(out / "receipt.json", receipt)
        return receipt
    except Exception:
        write_json(out / "failure.json", {"status": "failed", "candidate_ready": False,
                                          "watermark_status": "not_verified"})
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "import"):
        child = sub.add_parser(command)
        child.add_argument("original")
        child.add_argument("--ledger", required=True)
        child.add_argument("--strategy", choices=STRATEGIES, default="restructure")
        child.add_argument("--out", required=True)
        if command == "import":
            child.add_argument("--result", required=True)
            child.add_argument("--generation-route", choices=ROUTES, required=True)
            child.add_argument("--model-label", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            _, _, _, prepared = prepare(args.original, args.ledger, args.strategy)
            out = Path(args.out)
            out.mkdir(mode=0o700)
            write_json(out / "request.json", prepared)
            result = {k: v for k, v in prepared.items() if k not in {"request", "ledger_wording"}}
        else:
            result = import_result(args.original, args.ledger, args.result, args.out,
                                   args.generation_route, args.model_label, args.strategy)
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__,
                          "network_called": False, "watermark_status": "not_verified"}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if args.command == "prepare" else 1


if __name__ == "__main__":
    sys.exit(main())
