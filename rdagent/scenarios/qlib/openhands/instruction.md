# Qlib factor research and implementation

Complete one daily equity factor experiment in this conversation. Generate the hypothesis, implement and validate it, run the fixed-model Qlib comparison, then interpret the results. The only research variable is the proposed feature. The baseline uses Alpha20, and the candidate uses Alpha20 plus your feature. Both use the same LightGBM (`LGBModel`), hyperparameters, label, market, splits, strategy and costs.

## Research brief

{brief}

## Date splits

{splits}

## Paths and interface

- Write `./hypothesis.json` with four nonempty string fields: `name`, `hypothesis`, `formula`, and `signal_timing`.
- Write `./factor.py` as a standalone script. When the tool executes it, the working directory contains `./daily_pv.h5` with HDF5 key `data`. Its adjusted daily price-volume fields include `$open`, `$high`, `$low`, `$close`, `$volume` and `$factor`.
- `python factor.py` must write `./result.h5` with key `data`. Output a pandas DataFrame indexed by `(datetime, instrument)`, with unique sorted keys and exactly one numeric column matching the hypothesis name.
- Run `./experiment validate` for schema, variation, missingness and historical prefix checks. The tool uses only observations through the validation cutoff and writes `./validation.json`.
- Run `./experiment backtest` after validation passes and the candidate is frozen. It writes baseline, candidate and delta metrics to `./backtest.json`.
- Write your evidence-based conclusion to `./report.md`. The comparison's test interval is a holdout for this experiment.

{finance_skill}

{workflow}
