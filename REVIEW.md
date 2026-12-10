# Review rules

These rules are for code review only. The bundled `/code-review` reads this file from the repository root as committed on the remote's default branch, so push changes to it before relying on them; `/ml-review` reads the local copy. It stays at the root because that is where `/code-review` looks. General project rules belong in `.claude/CLAUDE.md`.

## What to report

- Report defects that affect correctness, security, data integrity, reproducibility or compatibility. Skip style and formatting; the formatter and linter own those.
- For each finding give the severity (blocker, major or minor), the condition under which it goes wrong, the evidence (file and line, quoted) and the impact. Suggest a fix only when it is clear.
- For a bug fix, check both that the fix works and that it breaks nothing else, and expect a regression test that fails without the fix.
- Say what you checked and what you did not. "No findings" covers only what you checked.

## ML and IR code

- Numerics: masked or padded positions in softmax and log-sum-exp, fp16 and bf16 overflow, epsilon placement, the axis of each reduction, loss reduction with padding.
- Data: leakage across query, user, session or time splits; test data used for tuning; train/serve skew in preprocessing or tokenization; unseeded or nondeterministic steps.
- Metrics: the ideal DCG of nDCG computed from all judged documents, consistent cutoffs, ties, queries without relevant documents, macro versus micro averaging.
- Sampling: negatives that can contain positives, duplicate in-batch negatives, the sign and frequency estimate of a logQ correction.
- Claims: comparisons under different settings, single-seed conclusions, results without confidence intervals.

## Security

- Secrets, tokens, personal paths or personal data in code, logs, fixtures or notebooks.
- Loading untrusted pickles or checkpoints (`pickle`, `joblib`, `torch.load` without `weights_only=True`), `trust_remote_code=True`, and models or datasets without a pinned revision.
- Shell, SQL or template injection; `subprocess` with `shell=True` on input that is not constant.
- New dependencies: does the package exist, is it the intended one, and is it maintained.
