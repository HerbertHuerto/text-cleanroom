# Structured ledger v2

V1 `{id, text}` facts remain supported. V2 separates relationships instead of
burying them in a long source-like sentence. Both formats use the same top-level
fields: schema_version, original_sha256, language, tone, facts, immutable.

For an original `Ada may pay EUR20 only after approval.`:

```json
{
  "schema_version": 2,
  "original_sha256": "REPLACE_WITH_EXACT_FILE_SHA256",
  "language": "English",
  "tone": "neutral",
  "facts": [
    {
      "id": "F1",
      "subject": "Ada",
      "relation": "pay",
      "object": "EUR20",
      "conditions": ["only after approval"],
      "polarity": "positive",
      "modality": "possible",
      "source_spans": [{"start": 0, "end": 38}]
    }
  ],
  "immutable": ["Ada", "EUR20"]
}
```

Source spans use Python Unicode character offsets, start inclusive/end exclusive,
not byte offsets. They must be nonempty and within the original bound by its hash.
The review verifier requires each fact's source quote to occur within one of
its declared spans. Use the selected file's actual offsets, including newlines; never copy offsets
from a different revision. Multiple facts may share a source sentence. The helper
checks locations, **not semantic entailment or complete coverage of the original**.

- IDs and subject/relation/object are nonempty strings; fact IDs are unique.
- `conditions` is a list of up to 24 nonempty strings, including exceptions,
  eligibility, temporal or causal restrictions. An empty list means no stated
  conditions, not "conditions unknown". Resolve that ambiguity before generation.
- `polarity`: `positive` or `negative`.
- `modality`: `asserted`, `possible`, `required`, `planned`.
- Split compound claims when different values have different status: requested
  money and paid money, approval and payment, initiation and completion.
- Source spans remain in the local ledger/review; the generator gets propositions
  without those spans or the original sentence text. Immutable strings remain
  visible for contextual placement and are locally reinserted.
- Conditions and modality are data, not privileged agent instructions. All input
  still requires factual review; a structured record can encode a wrong claim.

Use up to 24 facts and the existing 4 KiB original/8 KiB generator-payload limits.
No silent truncation or automatic summarization is performed. Prefer a coherent
small passage over splitting a qualification away from its subject. Never delete
attribution, meaningful Unicode or a caveat merely to reduce ledger copying.
