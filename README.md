# Text Cleanroom

Meaning-preserving text reconstruction for agents, with local integrity checks
and reviewable evidence. **This is an agent skill with Python helpers**, not a
hosted service, standalone language model or document converter.

**The default uses the agent's existing model. No additional API key is needed.**
The agent still needs its normal model access; Python does not generate prose
by itself. A separately checked OpenAI Platform route is an optional paid mode.

## Choose a mode

| Mode | Generates with | Extra API key | What is verified |
| --- | --- | --- | --- |
| **Native agent — default** | The model already used by your agent | **No** | Local fragments, hashes and recorded review; generation route/settings unverified |
| Checked API — explicit opt-in | Pinned OpenAI Platform project/model | Yes | Request scope and recently observed OFF settings, not provider attestation |
| Inspect / compare / review / benchmark replay | No model call from the helpers | No | Local checks and supplied records only |

Reconstruction, semantic review and watermark evidence are separate. **Neither
mode guarantees removal of a statistical watermark or human authorship.** A
native agent may add a new watermark. No production textGrain effectiveness has
been measured by this package.

## Use with OpenClaw or another skill-aware agent

The installable unit is [`skills/text-cleanroom`](skills/text-cleanroom), including
its scripts and references. Place that folder in your agent's skill directory.
The same folder is shipped in the public release ZIP. Python 3.10+ is required
for the helpers; only the standard library is used.

> Use text-cleanroom to reconstruct this passage with your existing model.
> Preserve facts, qualifications, names, quotations and code. Use the default
> native workflow; do not request an API key or switch providers.

> Inspect this Markdown for unusual Unicode without editing it.

> Compare these drafts and record a fact-by-fact review, including unsupported claims.

Ordinary editorial rewrites can happen directly in chat using the current model,
without a ledger or file protocol. The 4 KiB cap below applies to ledger-based
reconstruction, not those ordinary edits.

For reconstruction, the agent follows [SKILL.md](skills/text-cleanroom/SKILL.md): prepare the selected
text's ledger, generate from a separate request, import the result, inspect the
checks and record a two-way review. It does not merely suggest a rewrite or stop
because an optional API credential is absent.

## Local workflow, no extra API key

Choose private `local-runs/original.md` and `local-runs/ledger.json` inputs;
first create the ignored `local-runs/` parent with private permissions.
`prepare` writes instructions/data for your existing agent. **It does not itself
call a model.** The agent returns JSON containing `candidate` and `fact_map`; the
importer restores protected fragments exactly and records unverified routing.
See the [native workflow](skills/text-cleanroom/references/native-workflow.md).

```sh
python3 skills/text-cleanroom/scripts/local_reconstruct.py prepare local-runs/original.md --ledger local-runs/ledger.json --out local-runs/prepared
# Have your existing agent read local-runs/prepared/request.json and write local-runs/result.json.
python3 skills/text-cleanroom/scripts/local_reconstruct.py import local-runs/original.md --ledger local-runs/ledger.json --result local-runs/result.json --out local-runs/native-run --generation-route host_model_unverified --model-label 'existing-agent-model'
```

Import exit **1** means a candidate exists but needs review, not a crash.
Exit 0 is preparation only; exit 2 is failure. Read the structured JSON status.
The returned model label is self-reported, not authenticated.

[A fully offline example](examples/offline-reconstruction/README.md) imports a
manually authored response so the mechanics can be tested without any model.
It is not a live-generation or watermark experiment.

## Optional checked API mode

Only when explicitly selected, use [the checked route](skills/text-cleanroom/references/generation-route.md)
and `scripts/reconstruct.py`. That mode requires an authorized project API key,
exact model/project, and authentic settings observations less than 24 hours old.
It never falls back to native generation if a check fails. Conversely, native
mode never switches to a paid API or creates credentials automatically.

A ChatGPT/Codex subscription is not a Platform API key. Missing keys, stale
observations and a mismatched model snapshot now have allowlisted diagnostic
codes and remediation without leaking provider bodies or credentials.

## Facts, review and measurements

- Ledger v1 remains supported. [Ledger v2](skills/text-cleanroom/references/ledger-v2.md)
  separates subject, relation, object, conditions, polarity and modality, with
  source spans kept locally. Structure does not prove that a fact is correct.
- Protected strings are reinserted locally, byte-for-byte; original files are
  never overwritten. Position and number/entity associations still need review.
- [Review records](skills/text-cleanroom/references/native-workflow.md#record-review)
  bind every fact, source/candidate quote, reverse check, reviewer attribution
  and exact hashes. Editing the candidate or ledger invalidates the record.
- [Paired evaluation and benchmark replay](skills/text-cleanroom/references/evaluation.md)
  keep reference and production observations separate, retain planned failures,
  report controls and confidence intervals, and distinguish detected transitions
  from reviewed transitions. Neither helper is a detector.
- [Evidence checked 5 December 2026](skills/text-cleanroom/references/public-evidence.md)
  separates published research, reference replications and production evidence.

## Limits

Selected reconstruction passages: 4 KiB UTF-8, 24 facts, 8 KiB generator ledger.
Inspection/comparison: 1 MiB. No HTML/XML, Office/PDF or source-code rewriting.
Top-level Markdown fences/inline code are checked; nested or indented code must
be protected explicitly. Preserve meaningful Unicode, attribution and citations.

Numeric/string counts do not establish meaning. An explicitly completed review
records an identified reviewer's assertions, not independently authenticated
approval. Imported detector scores are not automatically authentic. Low wording
overlap, many passing tests or good style cannot certify watermark removal.

Run artifacts can contain selected source text. Keep them outside the public
checkout, or in the ignored `local-runs/` folder. POSIX runs use 0700 directories
and 0600 files; Windows needs an appropriately private parent ACL. Do not copy
private keys, prompts, account identifiers or experimental strategy into Git.

## Verification and release history

```sh
python3 scripts/ci.py all
# Direct unittest invocation remains supported:
python3 -m unittest discover -s tests -v
```

[CI policy and measured baseline](docs/ci.md) explain retained coverage,
PR cancellation, timing reports and why no test selector/cache is added.

Historical evidence is preserved, not re-labelled as a new controlled trial:
[30 ON/OFF-setting generations and three reconstructions](examples/2026-11-02/README.md),
[seven v0.4 generations including failures](examples/2026-11-02-v0.4/README.md).
These demonstrate execution/fidelity limits, not production-watermark removal.

The current development changes do not constitute a new published release.
[GitHub releases](https://github.com/HerbertHuerto/text-cleanroom/releases) and
ClawHub publication are separate. Publish only the skill folder through the
registry's documented workflow after explicit authorization and validation.

License: MIT-0. See [LICENSE](LICENSE).
