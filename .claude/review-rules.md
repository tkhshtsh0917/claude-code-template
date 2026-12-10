# Review rules

<!--
A starting point, not a standard: delete what does not fit this project and
add what it needs. `.claude/CLAUDE.md` imports this file, so the rules apply to
`/code-review`, `/ml-review`, `/design-review` and any review you ask for, and an
edit takes effect in the next session. Keep it short; every line is read in
every session. General project rules belong in `.claude/CLAUDE.md` itself.
-->

Apply these rules whenever you review code or a design.

## What to report

- Report defects that affect correctness, security, data integrity, reproducibility or compatibility. Skip style and formatting; the formatter and linter own those.
- For each finding give the severity (blocker, major or minor), the condition under which it goes wrong, the evidence (file and line, quoted) and the impact. Suggest a fix only when it is clear.
- Say what you checked and what you did not. "No findings" covers only what you checked; never present it as a guarantee.

## Changes and tests

- Look across the change, not only the diff: tests, structure, dependencies, documentation and CI or release steps that it affects.
- For a fix, check separately that it works and that it breaks nothing else: inputs at the same boundary, other call paths, the state after a failure, compatibility. Expect a regression test that fails without the fix.
- Tests should check behaviour a user relies on, not restate the implementation. Tests that need external services or large data belong apart from the unit tests.
- Limits (sizes, counts, time) need a stated unit and scope, and tests at the boundary and past it.
- A change meant to keep behaviour (formatting, refactoring, renaming, moving) needs evidence that outputs match before and after, with the unit of comparison and what was not compared.
- Results already produced (logs, records of past runs) are not rewritten to look tidier.

## Performance and result claims

- Comparisons must use the same data, settings and environment, and say how they were measured (warm-up, repetitions, aggregation). Check that other inputs and paths did not get worse.
- Keep estimates apart from measurements, old results from new ones, and configured values from measured ones (e.g. a memory limit versus memory used).
- Decision rules (thresholds, pass/fail) are fixed before the results are seen.

## ML and IR code

- Numerics: masked or padded positions in softmax and log-sum-exp, fp16 and bf16 overflow, epsilon placement, the axis of each reduction, loss reduction with padding.
- Data: leakage across query, user, session or time splits; test data used for tuning; train/serve skew in preprocessing or tokenization; unseeded or nondeterministic steps.
- Metrics: the ideal DCG of nDCG computed from all judged documents, consistent cutoffs, ties, queries without relevant documents, macro versus micro averaging.
- Sampling: negatives that can contain positives, duplicate in-batch negatives, the sign and frequency estimate of a logQ correction.
- Claims: comparisons under different settings, single-seed conclusions, results without confidence intervals.

## Security and what gets published

- Secrets, tokens, personal paths, local directory layouts or personal data in code, logs, fixtures, notebooks, history or built artifacts.
- Loading untrusted pickles or checkpoints (`pickle`, `joblib`, `torch.load` without `weights_only=True`), `trust_remote_code=True`, and models or datasets without a pinned revision.
- Shell, SQL or template injection; `subprocess` with `shell=True` on input that is not constant.
- New dependencies: does the package exist, is it the intended one, is it maintained, and is its license acceptable. Demo or development tools do not belong in the product's runtime dependencies.
