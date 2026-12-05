# CI: fast feedback without weaker proof

Read [Vincent Koc's article](https://vincent.build/openclaw-ci-cost-reduction/)
and its pinned [OpenClaw implementation](https://github.com/openclaw/openclaw/blob/a7d05c7af04aa17ac57c994da238d0c60f058ca6/.github/workflows/ci.yml).
The useful rule here is to measure overhead and remove redundant starts, not
copy a large TypeScript repository's scheduler or headline percentage.

## Local entrypoint

```sh
python3 scripts/ci.py all
# Or separately:
python3 scripts/ci.py check
python3 scripts/ci.py test
```

Python 3.10+ and Git are sufficient; no dependency install, model or API key.
`check` compiles repository Python without executing it and checks local Markdown
file targets. It does not validate external URLs or heading anchors. `test` runs
full unittest discovery, recording whole-suite and slowest-case durations. Empty
discovery, all-skipped suites, real failures and unexpected successes fail.
`all` stops before tests when the cheap repository checks fail. Python-level
prints from discovery/test execution go to stderr; subprocess tests should capture
their child output. The explicit `--report` file is the canonical JSON artifact.

Optional `--report /private/path/new-report.json` writes a new JSON file, never
overwriting an earlier artifact. No timestamps from one run certify another
revision. Reports identify Python/platform, checkout HEAD and whether the tree is
clean (including untracked inputs even if Git normally hides them); dirty-tree
proof is labelled a working-tree candidate, not committed-head validation. Actions step summaries retain test timings on the run.

## Workflow admission and gates

- Pull requests run once per revision, not again through a feature-branch push.
- Main pushes, `v*` tags and manual dispatch still run the complete matrix.
- Only superseded PR revisions cancel one another. Main, tag and manual runs use
  distinct run IDs, so a newer change cannot replace their pending exact-head proof.
- Both Ubuntu and Windows run Python 3.10 and 3.13: four combinations, no removed
  platform/version boundary. Job names remain the existing matrix test names.
- The existing `fail-fast: true` behavior is preserved: a cheap failure can stop
  the other jobs' expensive setup. All four combinations must pass for green;
  cancelled jobs are not passing proof and cannot qualify a release.
- Ten-minute job timeout bounds stalled setup/tests. Checkout remains shallow,
  with read-only permissions and no persisted Git credentials.

There is no path-based skip: SKILL.md, reference Markdown and examples can change
agent behavior or be runtime test fixtures. The full suite takes seconds, so a
selector/planner job could cost more than it avoids. No dependency cache is added
because this project has no third-party runtime/test dependencies. No remote
review service is automatically requested on each push.

## Baseline and evidence limits (5 December 2026)

The nine existing workflow runs were main/tag pushes, not observed duplicate
PR/push runs. A main run and release-tag run on the same SHA are separate intentional
qualification events; they are not counted as wasted duplicates.

Three successful historical runs were inspected at step level. In the latest
[v0.4.0 run](https://github.com/HerbertHuerto/text-cleanroom/actions/runs/41367810791),
tests took 1–5 seconds per combination; Windows Python 3.10 setup took 47 seconds.
Those runs precede the current development changes. The local pre-audit suite had
98 cases and a three-run median of about 1.81 seconds on Python 3.12.3/Linux.
Neither is a before/after CI experiment on the same changed revision.

The repository is public and uses standard GitHub-hosted runners, whose compute
is [free under GitHub's published policy](https://docs.github.com/en/billing/concepts/product-billing/github-actions).
No invoice saving, quota change or Blacksmith adoption is claimed. Structural
reductions in redundant PR starts matter only when those events occur. Workflow
latency must be measured after authorized publication on the exact new SHA;
local command timings are not remote queue/setup timings.

## Test audit decisions

The full suite was audited by production owner/behavior, not deletion percentage.
Repeated complete-review fixture construction in benchmark tests has one helper;
all its consumer scenarios remain. Equal-count numeric swaps, code/Unicode
preservation, route failures, local CLI behavior, v2 anchors, hash binding and
benchmark denominator/control regressions protect distinct contracts and stay.

The CI helper's tests exercise its actual CLI against a disposable Git fixture:
syntax/link rejection before test execution, actual success/failure, all-skipped
and empty discovery, measured reporting and no report overwrite. These are new
behavior contracts, not source-string greps. Fault injection is performed in an
isolated temporary copy during audit; normal CI never mutates production source.
Keep future additions justified by an observable behavior and a plausible fault.
