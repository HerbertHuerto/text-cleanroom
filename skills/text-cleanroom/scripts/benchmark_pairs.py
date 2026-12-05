#!/usr/bin/env python3
"""Replay paired observations and fidelity records. Does NOT run a detector."""

import argparse
import json
import math
from pathlib import Path
import sys

from check_text import read_text
from evaluate_pairs import evaluate, number
from review_candidate import validate_review_report
from route_policy import load_json, require_keys


def interval(successes, total):
    """Two-sided Wilson 95% interval, not a population-wide guarantee."""
    if not total:
        return None
    z = 1.959963984540054
    fraction, denominator = successes / total, 1 + z * z / total
    center = (fraction + z * z / (2 * total)) / denominator
    radius = z * math.sqrt(fraction * (1 - fraction) / total + z * z / (4 * total * total)) / denominator
    return [max(0.0, center - radius), min(1.0, center + radius)]


def detected(score, detector):
    score = number(score)
    return score >= detector["threshold"] if detector["positive_when"] == "at_least" else score <= detector["threshold"]


def negative_controls(controls, root, detector):
    if not isinstance(controls, list) or not 1 <= len(controls) <= 10000:
        raise ValueError("negative controls are required, not inferred from an OFF setting")
    false_positives, eligible, hashes, origins = 0, 0, set(), {}
    fixtures, fixture_positives, unscored, unknown_length = 0, 0, 0, 0
    outcomes = []
    for control in controls:
        require_keys(control, {"text", "sha256", "score", "tokens", "origin"})
        if not isinstance(control["text"], str) or not control["text"]:
            raise ValueError("negative control text path required")
        origin = control["origin"]
        if origin not in ("human_authored", "known_unmarked_reference", "synthetic_test_fixture"):
            raise ValueError("negative control origin must be explicit")
        _, actual = read_text(root / control["text"])
        if actual != control["sha256"] or actual in hashes:
            raise ValueError("negative control hash mismatch or duplicated text")
        hashes.add(actual)
        origins[origin] = origins.get(origin, 0) + 1
        count = control["tokens"]
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("negative control tokenizer count must be nonnegative or explicitly unknown")
        unknown_length += count is None
        outcome = {"text_sha256": actual, "origin": origin, "score": control["score"], "tokens": count}
        outcomes.append(outcome)
        if control["score"] is None:
            unscored += 1
            outcome["outcome"] = "score_unavailable"
            continue
        positive = detected(control["score"], detector)
        if count is None or count < detector["minimum_tokens"]:
            outcome["outcome"] = "length_unavailable" if count is None else "below_minimum"
            continue
        if origin == "synthetic_test_fixture":
            fixtures += 1
            fixture_positives += positive
            outcome["outcome"] = "synthetic_fixture_only"
        else:
            eligible += 1
            false_positives += positive
            outcome["outcome"] = "measured_positive" if positive else "measured_negative"
    return {"negative_control_origins": origins, "negative_control_outcomes": outcomes,
            "eligible_negative_controls": eligible,
            "unscored_controls": unscored, "unknown_length_controls": unknown_length,
            "false_positives": false_positives, "observed_fpr": false_positives / eligible if eligible else None,
            "fpr_wilson_95": interval(false_positives, eligible),
            "fixture_control_statistics": {"eligible": fixtures, "positive": fixture_positives,
                                           "positive_fraction": fixture_positives / fixtures if fixtures else None}}


def failed_cases(failures, root, detector, original_hashes):
    if not isinstance(failures, list) or len(failures) > 1000:
        raise ValueError("failures must be a bounded list")
    rows, eligible, unknown = [], 0, 0
    for item in failures:
        fields = {"id", "original", "original_sha256", "original_score", "original_tokens", "reason"}
        if "candidate" in item:
            fields |= {"candidate", "candidate_sha256", "candidate_tokens"}
        if "candidate_score" in item:
            fields.add("candidate_score")
        require_keys(item, fields)
        if not isinstance(item["id"], str) or not item["id"] or not isinstance(item["original"], str):
            raise ValueError("failed case requires identity and original path")
        if item["reason"] not in ("generation_failed", "refused", "import_failed", "detector_unavailable", "tokenizer_unavailable"):
            raise ValueError("unsupported failure reason")
        _, actual = read_text(root / item["original"])
        if actual != item["original_sha256"] or actual in original_hashes:
            raise ValueError("failed case original mismatch or repeated original document")
        original_hashes.add(actual)
        count = item["original_tokens"]
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("failed case tokenizer count must be nonnegative or explicitly unknown")
        eligibility = "not_eligible"
        if item["original_score"] is None:
            eligibility = "unknown"
        elif detected(item["original_score"], detector):
            if count is None:
                eligibility = "unknown"
            elif count >= detector["minimum_tokens"]:
                eligibility = "eligible"
        unknown += eligibility == "unknown"
        eligible += eligibility == "eligible"
        candidate_hash = None
        if item.get("candidate") is not None:
            if not isinstance(item["candidate"], str) or not item["candidate"]:
                raise ValueError("unscored candidate path must be nonempty")
            _, candidate_hash = read_text(root / item["candidate"])
            if candidate_hash != item["candidate_sha256"]:
                raise ValueError("unscored candidate hash mismatch")
            count = item["candidate_tokens"]
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError("unscored candidate tokenizer count must be nonnegative or explicitly unknown")
        elif "candidate" in item and (item["candidate_sha256"] is not None or item["candidate_tokens"] is not None):
            raise ValueError("absent unscored candidate cannot carry a hash/token count")
        candidate_score = item.get("candidate_score")
        if candidate_score is not None:
            number(candidate_score)
            if candidate_hash is None:
                raise ValueError("a candidate score must be bound to existing text bytes")
        rows.append({"id": item["id"], "outcome": item["reason"], "original_score": item["original_score"],
                     "original_sha256": actual, "candidate_sha256": candidate_hash,
                     "original_tokens": item["original_tokens"], "baseline_eligibility": eligibility,
                     "candidate_score": candidate_score, "candidate_tokens": item.get("candidate_tokens"),
                     "review_report_sha256": None})
    return rows, eligible, unknown


def bound_review(record, root, original_hash, candidate_hash):
    require_keys(record, {"path", "sha256"})
    if not isinstance(record["path"], str) or not record["path"]:
        raise ValueError("review report path required")
    review, actual_hash = load_json(root / record["path"])
    if actual_hash != record["sha256"]:
        raise ValueError("review report hash mismatch")
    return validate_review_report(review, original_hash, candidate_hash), actual_hash


def summarize(path):
    manifest, manifest_hash = load_json(path)
    require_keys(manifest, {"schema_version", "runs"})
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise ValueError("unsupported benchmark schema")
    if not isinstance(manifest["runs"], list) or not 1 <= len(manifest["runs"]) <= 100:
        raise ValueError("benchmark requires 1 to 100 runs")
    root, rows, seen = Path(path).resolve().parent, [], set()
    for run in manifest["runs"]:
        require_keys(run, {"id", "strategy", "language", "domain", "key_id", "tokenizer", "calibration_id",
                           "measurements", "planned_pair_ids", "reviews", "negative_controls", "failures"})
        for field in ("id", "strategy", "language", "domain", "key_id", "tokenizer", "calibration_id", "measurements"):
            if not isinstance(run[field], str) or not run[field].strip():
                raise ValueError("benchmark identifiers must be nonempty strings")
        if run["id"] in seen:
            raise ValueError("duplicate run ID")
        seen.add(run["id"])
        data, _ = load_json(root / run["measurements"])
        report = evaluate(root / run["measurements"], allow_empty=True)
        pairs, detector = data["pairs"], data["detector"]
        hashes = {p["original_sha256"] for p in pairs}
        if len(hashes) != len(pairs):
            raise ValueError("a benchmark run requires distinct original documents, not repeated windows/draws")
        failures, failed_eligible, unknown_baselines = failed_cases(run["failures"], root, detector, hashes)
        planned, ids = run["planned_pair_ids"], [p["id"] for p in pairs] + [f["id"] for f in failures]
        if (not isinstance(planned, list) or not all(isinstance(s, str) for s in planned)
                or not 1 <= len(planned) <= 1000 or len(planned) != len(set(planned))
                or len(ids) != len(set(ids)) or set(planned) != set(ids)):
            raise ValueError("all declared planned pairs and failures must be retained")
        reviews = run["reviews"]
        if not isinstance(reviews, dict) or set(reviews) != set(planned):
            raise ValueError("every planned case requires a review report or explicit null")
        reviewed, faithful_transitions = 0, 0
        for failed in failures:
            review_path = reviews[failed["id"]]
            if review_path is None:
                continue
            if failed["candidate_sha256"] is None:
                raise ValueError("a failed case without a candidate cannot carry a candidate review")
            complete, report_hash = bound_review(review_path, root, failed["original_sha256"], failed["candidate_sha256"])
            failed["review_report_sha256"] = report_hash
            reviewed += complete

        for pair, observation in zip(pairs, report["observations"]):
            observation["review_report_sha256"] = None
            review_path = reviews[pair["id"]]
            if review_path is None:
                continue
            complete, report_hash = bound_review(review_path, root, pair["original_sha256"], pair["candidate_sha256"])
            observation["review_report_sha256"] = report_hash
            if complete:
                reviewed += 1
                faithful_transitions += observation["outcome"] == "detected_to_not_detected"
        # Original eligibility is independent of whether generation succeeded or
        # shortened the candidate below the detector's range.
        eligible = failed_eligible + sum(detected(p["original_score"], detector)
                                        and p["original_tokens"] >= detector["minimum_tokens"] for p in pairs)
        scorable, transitions = report["eligible_baseline_detected_pairs"], report["detected_to_not_detected_pairs"]
        rows.append({**{k: run[k] for k in ("id", "strategy", "language", "domain", "key_id", "tokenizer", "calibration_id")},
                     "detector": detector, "measurements_sha256": report["manifest_sha256"],
                     "planned_pairs": len(planned), "eligible_detected_baselines": eligible,
                     "scorable_baseline_detected_pairs": scorable,
                     "unscored_failures": len(failures), "unknown_baseline_failures": unknown_baselines,
                     "detected_to_not_detected_pairs": transitions,
                     "transition_fraction": transitions / eligible if eligible else None,
                     "scorable_transition_fraction": transitions / scorable if scorable else None,
                     "transition_wilson_95": interval(transitions, eligible),
                     "complete_review_records": reviewed,
                     "reviewed_detected_to_not_detected_pairs": faithful_transitions,
                     "reviewed_transitions_per_eligible_baseline": faithful_transitions / eligible if eligible else None,
                     **negative_controls(run["negative_controls"], root, detector),
                     "outcomes": report["observations"] + failures})
    return {"status": "supplied_benchmark_replayed", "manifest_sha256": manifest_hash, "runs": rows,
            "pooling": "none_across_keys_domains_languages_or_configurations",
            "score_and_review_authenticity": "not_independently_verified",
            "interval_assumption": "independent_documents_not_overlapping_windows_or_repeated_draws_from_one_source",
            "production_textgrain_removal": "not_established", "network_called": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    args = parser.parse_args(argv)
    try:
        result = summarize(args.manifest)
    except Exception as exc:
        print(json.dumps({"status": "benchmark_failed", "error_type": type(exc).__name__}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
