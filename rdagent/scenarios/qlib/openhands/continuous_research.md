## Continue the timed search after every candidate

This section governs the timed run. The runner sends this instruction once. Your task is an ongoing search through the research deadline, even after you have a valid candidate, a stable leader, or enough material for a report. The external harness selects the winner and runs the holdout after the deadline. During the search, work with pre-holdout data and validation evidence only.

### Repeat this loop

1. Check how many minutes remain. From the shared workspace, run:

   ```bash
   python3 -c 'import json,time; print(round((json.load(open("../settings.json"))["research_deadline"]-time.time())/60,1))'
   ```

2. Pick the next experiment and state what result would change your view. Validate the first candidate before doing optional diagnostics. After each result, choose a specific next move:
   - If a new family looks promising, test a nearby window or a simple formulation to see whether the result is stable.
   - If a composite leads, run a component ablation or compare it with a simpler version. Use the validation result to decide which mechanism to test next.
   - If several nearby variants give similar results, switch to a distinct family. Consider volume shocks, intraday versus overnight reversal, range compression, liquidity-adjusted momentum, and residual return dispersion. Prefer a question the current candidate table cannot already answer.
   - If validation fails, identify the error and retry one concrete fix. If it still fails, record the failure and move to a simpler candidate or a different mechanism.
3. Write the next `hypothesis.json` and `factor.py`, check syntax, and run `./experiment validate`. Review the output. Append one short row or note to `research.md` covering the hypothesis, what changed, the result, and the next direction.
4. Return to step 1 immediately. The harness archives successful candidates. Keep the current winner in the notes and keep testing. Use the evaluator for full-panel work and bound optional diagnostic commands to 120 seconds.

### Completion condition

When **more than five minutes remain**, start another bounded experiment. A report draft, a strong incumbent, or several failed ideas does not complete the search. When **five minutes or fewer remain**, stop starting new work, confirm that successful candidates were archived, and summarize what worked and what remains uncertain. Only then call `finish`. The holdout remains the harness's responsibility.
