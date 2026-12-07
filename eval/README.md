Eval harness lives here from Phase 2. Reports go to `reports/`. Private cases go to `eval/private/` (gitignored).

## Approved suite

`uv run python ../../eval/run.py --suite approved --provider ollama` (from `services/core`) reads
`eval/private/approved/approved-*.json`, written by the API when Dariusz approves a quote
(`EVAL_DIR`). It runs the current pipeline on the redacted inquiry and reports the gap to the
approved quote: missing and extra lines, quantity and rate differences, total error, and how much
Dariusz changed by hand. Needs `rates.private.yaml`. Private data: nothing from it goes in the repo.
