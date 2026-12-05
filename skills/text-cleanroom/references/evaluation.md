# Paired evaluation, without inventing detector evidence

`scripts/evaluate_pairs.py` summarizes already collected detector observations.
It does not call a detector, guess a secret key, use AI-style scores, or establish
the authenticity of imported scores. Do not fill a manifest with invented values
to demonstrate effectiveness. Unit-test fixtures are not experimental results.

For an authorized detector, preserve the same detector version, key/configuration,
tokenizer, decision threshold and direction for original and candidate. Use a
non-secret configuration ID, never publish a secret detector key. Store the texts
unchanged and bind their SHA-256 hashes to the score export. Include every planned
case, including failures; never report only successful rewrites. Run a known
positive and known negative control and establish the threshold independently of
the texts being evaluated. Follow the detector's access and usage conditions.

The manifest is a JSON object with `schema_version: 1`, `detector`, and `pairs`:

- `detector`: `name`, `version`, `scope` (`reference_known_key` or
  `production_authorized`), `configuration_id`, finite `threshold`, `positive_when`
  (`at_least` or `at_most`), and positive integer `minimum_tokens`.
- Each pair: unique `id`; `original`/`candidate` UTF-8 text file paths relative to
  the manifest; `original_sha256`/`candidate_sha256`; finite
  `original_score`/`candidate_score`; positive integer
  `original_tokens`/`candidate_tokens` counted using that detector's tokenizer.

```sh
python3 /path/to/text-cleanroom/scripts/evaluate_pairs.py measurements.json
```

The report distinguishes unchanged detection, detected-to-not-detected, undetected
baselines and insufficient length. Only eligible detected baselines enter the
transition denominator. A low score on an already negative original is not removal
evidence. Scores and counts are supplied observations, not independently verified.
A transition under a reference watermark says nothing conclusive about production
textGrain. Even an authorized production detector's negative is not universal absence.
Keep fidelity review and watermark measurements as separate columns in any report.

## Optional controlled ON/OFF experiment

With explicit authorization, an isolated test project can enable the provider's
watermark while the reconstruction project remains OFF. Do not change the user's
working organization/default project for an experiment. The flag is scoped to
organization/project and models, not a secret key provided to the customer.

Use the same pinned model, prompts and generation settings in both conditions;
record settings observations and routing for each. Randomize/interleave order and
collect multiple independent samples per prompt, with held-out prompts for any
statistical classifier. Stratify by length, language and domain, preserve all
outcomes, and compare original/reconstructed text alongside positive/negative
controls. Do not claim a handful of samples or vocabulary differences identify
the production secret or produce an official detector. Without authorized detector
access, this measures distributional differences, not certified watermark removal.

Current production evidence: **not measured by this package**. OpenAI's text
detector access is separately approved; enabling generation watermarking does not
grant access. [Official guidance](https://developers.openai.com/api/docs/guides/content-provenance)

## Benchmark replay with controls and fidelity (development)

`benchmark_pairs.py` builds on the paired evaluator. It **does not collect scores,
run a detector, authorize access or certify imported records**. Actual matching
reference/production measurements must be collected separately under the applicable
access and usage conditions. Do not query a gated service as an unauthorized
optimization oracle. Reference replicas require their own documented key/config.

A benchmark manifest has `schema_version: 1` and `runs` (1–100 entries). Each run:

- `id`, `strategy`, `language`, `domain`, `key_id`, `tokenizer`, `calibration_id`:
  nonempty, non-secret identifiers. Never put the secret watermark key here.
- `measurements`: relative path to an unchanged v1 paired-evaluation manifest.
  Its own text paths remain relative to that measurement manifest.
- `planned_pair_ids`: all declared planned IDs, exactly matching measured pairs
  plus the explicit `failures` list. Declaring a plan is not independent proof
  of preregistration. Unknown/missing scores cannot be fabricated to complete it.
- `reviews`: mapping from every planned ID to an object with `path` (a
  `review_candidate.py` report) and exact report-file `sha256`, or explicit null
  for unreviewed cases. Reports must bind the same text hashes; their own pinned
  digests are retained in each case outcome. Replacing a report requires an
  explicit manifest update, not silent changes under the same benchmark hash.
  These are supplied review assertions, not authenticated semantic judgements.
- `failures`: list (possibly empty) of unscored failures. Each has `id`, `original`
  (relative to benchmark), `original_sha256`, `original_score` (finite or null if
  unavailable), `original_tokens` (nonnegative count or explicit null), and `reason`:
  `generation_failed`, `refused`, `import_failed`, `detector_unavailable`, or
  `tokenizer_unavailable`. For an existing unscorable candidate also supply
  `candidate`, `candidate_sha256`, `candidate_tokens` (all three together; the count
  may be zero or null). Optional `candidate_score` preserves a finite detector score even
  when its independent token count is unknown; omit it or use null if unavailable.
  Scores require existing candidate bytes. A failure/unscorable case never becomes
  a scored transition just because a partial measurement exists. It can retain
  a complete fidelity review without invented scores/counts. Without a candidate,
  the review must be null. A measured
  positive original remains in the full denominator even when no candidate exists.
  Unknown scores or unknown lengths for otherwise detected originals remain
  explicit; they cannot establish baseline eligibility. Never invent token counts.
  An all-failure run can reference a v1 measurements manifest with empty `pairs`;
  the standalone paired-evaluation command still requires at least one pair.
- `negative_controls`: 1–10,000 records, each with `text` (path relative to benchmark),
  exact `sha256`, finite `score` (or null when unavailable), nonnegative detector-tokenizer
  `tokens` (or null when unavailable), and `origin`:
  `human_authored`, `known_unmarked_reference`, or `synthetic_test_fixture`.
  Only genuine known-unmarked controls can estimate a meaningful false-positive
  rate; an API OFF setting does not establish human authorship/negative ground truth.
  Synthetic fixtures test code paths only. They are reported separately and never
  enter measured FPR or its interval; fixture-only runs have null measured FPR.
  Missing scores/counts are retained explicitly and excluded from measured FPR;
  never invent them. All origin labels remain self-reported.

```sh
python3 scripts/benchmark_pairs.py benchmark.json
```

The report keeps each run/key/configuration/language/domain separate, with:

- all eligible detected originals, including failed generation and undersized
  candidates, plus a separate scorable-pair denominator and rate;
- separately counted complete review records and reviewed transitions, using the
  full eligible-original denominator rather than hiding failures; minimal bare
  status/hash JSON is not accepted as a completed attributed review report;
- measured negative-control false positives/denominator, plus separate fixture
  counts, origin inventory and per-control hash/score/count/outcome, retaining
  partial or zero-length measurements without inserting them in FPR;
- Wilson 95% intervals, which can remain very wide on tiny samples.

Intervals assume independent documents. Repeated original hashes in one run and
duplicate negative-control hashes are rejected. Overlapping but nonidentical
windows remain a research-design issue: never count them as independent documents.
Keep calibration and held-out evaluation data separate; span/key/domain labels and
scores are not verified automatically. Do not pool dependent runs or call a
one-key result robust to every key. No actual reference or production experiment
is included merely because synthetic unit tests exercise the replay tool.
