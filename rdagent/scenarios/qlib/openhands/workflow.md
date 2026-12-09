## Workflow

1. Propose one economic mechanism and falsifiable directional prediction. Record the formula, grouping, lookback, and observability in `hypothesis.json`.
2. Implement the factor in `factor.py` and run `python -m py_compile factor.py`.
3. Run `./experiment validate`. Read the result, review the code for leakage or formula mistakes, and fix specific failures before retrying. The prefix check is evidence about the tested split, and the code review must also check signal timing.
4. Freeze the hypothesis and implementation. Run `./experiment backtest` once and wait for the terminal command to finish. If the terminal reports a still-running process, poll it. Diagnose infrastructure errors from the tool output before retrying the same candidate.
5. Read the measured baseline, candidate and delta values. Write `report.md` with the hypothesis, validation evidence, IC and Rank IC, portfolio metrics where available, and an interpretation of any disagreement between signal and portfolio performance. Draw a conclusion scoped to this one comparison.
