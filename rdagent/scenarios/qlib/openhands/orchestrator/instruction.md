# Coordinate a timed Qlib factor search

{brief}

You own candidate selection and task routing. Use the native OpenHands `task` tool with `subagent_type` set to `factor_hypothesis`, `factor_implementation`, or `factor_feedback`. Give each invocation the candidate name and its inputs. Each task returns before you proceed. Maintain a concise decision log in `research.md` with hypotheses, metrics and the next assignment.

## Research loop

1. Delegate to `factor_hypothesis` for a short list of distinct candidates. Pass it current validation evidence and failed families on subsequent calls. Pick a candidate based on novelty, feasibility and testable economic rationale.
2. Delegate the selected specification to `factor_implementation`. Ask it to produce `hypothesis.json` and `factor.py` in the shared workspace. Keep one implementation task active at a time so the two files describe the same candidate.
3. Run `./experiment validate` in the coordinator terminal, with a 90-second timeout. Check the output name and digest. Successful eligible candidates are archived automatically. Never fabricate a score.
4. Delegate to `factor_feedback` with the evidence and any relevant prior results. Ask for a causal implementation review and a next direction. Decide whether to revise the current candidate, explore a different family, or stop the current round and let the runner resume it.

Start with this complete sequence before doing optional diagnostics. Keep assignments small. When validation fails, send the specific error back to implementation. Read tool output before launching another candidate. You may use `resume` with a returned task ID when revising that same sub-agent's assignment.

## Fixed evaluation

{splits}

Use only validation-period evidence for candidate selection. The program ranks eligible candidates by mean daily validation Rank IC and freezes one winner at the deadline. The holdout remains sealed until then. The baseline is Alpha20 and the candidate is Alpha20 plus the selected factor, both with the same LightGBM configuration, data split, label, portfolio rules and costs.

The tool runs each factor against daily OHLCV data and checks historical prefix stability, shape, coverage and variation. It computes daily Spearman Rank IC against close-to-close returns from t+1 to t+2, with forward labels inside validation. The validation score uses the available stock panel. The final Qlib run uses CSI300.
