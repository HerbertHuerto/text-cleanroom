"""Ledger validation shared by checked API and explicitly unverified local routes."""

import json

from islands import RESERVED, freeze
from route_policy import load_json, require_keys

MAX_ORIGINAL_BYTES = 4096
MAX_LEDGER_PAYLOAD_BYTES = 8192


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def fact_text(fact):
    if "text" in fact:
        return fact["text"]
    return " ".join([fact["subject"], fact["relation"], fact["object"],
                     fact["polarity"], fact["modality"], *fact["conditions"]])


def ledger_input(path, original, original_hash, strategy, strategies):
    if len(original.encode("utf-8")) > MAX_ORIGINAL_BYTES:
        raise ValueError("reconstruction supports at most 4 KiB of selected prose")
    ledger, ledger_hash = load_json(path)
    require_keys(ledger, {"schema_version", "original_sha256", "language", "tone", "facts", "immutable"})
    version = ledger["schema_version"]
    if type(version) is not int or version not in {1, 2}:
        raise ValueError("unsupported ledger schema")
    if ledger["original_sha256"] != original_hash:
        raise ValueError("ledger belongs to a different original")
    if not all(nonempty(ledger[k]) for k in ("language", "tone")):
        raise ValueError("ledger language and tone are required")
    facts = ledger["facts"]
    if not isinstance(facts, list) or not 1 <= len(facts) <= 24:
        raise ValueError("reconstruction requires 1 to 24 facts")
    seen, generation_facts = set(), []
    for fact in facts:
        fields = {"id", "text"} if version == 1 else {
            "id", "subject", "relation", "object", "conditions", "polarity", "modality", "source_spans"}
        require_keys(fact, fields)
        strings = ["id", "text"] if version == 1 else ["id", "subject", "relation", "object"]
        if not all(nonempty(fact[k]) for k in strings):
            raise ValueError("fact strings must be nonempty")
        if fact["id"] in seen:
            raise ValueError("duplicate fact ID")
        seen.add(fact["id"])
        if version == 2:
            if fact["polarity"] not in ("positive", "negative"):
                raise ValueError("invalid fact polarity")
            if fact["modality"] not in ("asserted", "possible", "required", "planned"):
                raise ValueError("invalid fact modality")
            if (not isinstance(fact["conditions"], list) or len(fact["conditions"]) > 24
                    or not all(nonempty(c) for c in fact["conditions"])):
                raise ValueError("conditions must be a bounded list of strings")
            spans = fact["source_spans"]
            if not isinstance(spans, list) or not 1 <= len(spans) <= 24:
                raise ValueError("each structured fact requires source spans")
            for span in spans:
                require_keys(span, {"start", "end"})
                if (type(span["start"]) is not int or type(span["end"]) is not int
                        or not 0 <= span["start"] < span["end"] <= len(original)):
                    raise ValueError("invalid source character span")
        # Source locations stay local. They are anchors, not semantic proof or
        # an excuse to send the original surface wording back to the generator.
        generation_facts.append({k: v for k, v in fact.items() if k != "source_spans"})
    immutable = ledger["immutable"]
    if not isinstance(immutable, list) or len(immutable) > 200:
        raise ValueError("immutable must be a bounded list")
    if any(not isinstance(s, str) or not s or s not in original for s in immutable):
        raise ValueError("each immutable string must occur in the original")
    if strategy not in strategies:
        raise ValueError("unsupported reconstruction strategy")
    if RESERVED in json.dumps([ledger["language"], ledger["tone"], generation_facts], ensure_ascii=False):
        raise ValueError("ledger contains a reserved immutable-island marker")
    payload = {"language": ledger["language"], "tone": ledger["tone"], "facts": generation_facts,
               "strategy": strategies[strategy], "immutable_islands": freeze(original, immutable)}
    if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > MAX_LEDGER_PAYLOAD_BYTES:
        raise ValueError("reconstruction ledger payload exceeds 8 KiB")
    return ledger, ledger_hash, payload
