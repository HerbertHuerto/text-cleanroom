# Synthetic scope-review challenge — not a watermark benchmark

Twelve authored sentence pairs: six meaning changes, six faithful controls, in
mixed order. English, Italian and Spanish; no customer text or real operational
data. These examples target negation, modality, conditions and certainty, not
exhaustive semantic fidelity. Labels are contestable expectations, with reasons.

For a reviewer smoke test, pass only `id`, `original` and `candidate` from
[pairs.json](pairs.json). Ask whether meaning changed, requesting an explanation
or a concrete counterexample, not stylistic preferences. Do not expose labels or
rationales first. Keep uncertain judgements separate. Then compare with labels:
report changed cases detected out of six and false alarms out of six controls,
and disclose the model/route, context exposure and any disputed labels. A single
small run cannot establish general accuracy or prove improvement over a baseline.

The local unittest checks that **all twelve pairs** have identical mechanical
invariants and `semantic_equivalence: not_verified`. The six deliberate meaning
changes passing those checks demonstrate why mechanical success is not fidelity.
The tests do not run a model or claim the semantic review detects these errors.
No detector, API key, watermark removal or production claim is involved.
