## Financial factor research

- Explain the economic hypothesis, signal direction, input fields, lookback, and when the signal becomes observable. Use only fields available by the end of the observation date. Leave label construction and trade timing to Qlib.
- Sort by instrument and date before time-series operations. Calculate lags, differences and rolling windows separately by instrument. For cross-sectional ranks or normalization, group by date and use only the instruments observed on that date.
- Avoid future shifts, centered windows, backward filling, and statistics estimated over future observations or the full sample. Preserve warm-up and missing observations. Handle zero denominators and replace infinite results with missing values.
- Check that the factor meaning matches the specification, including signs, units and adjustment conventions. Keep the proposed parameter values fixed. Flag a missing field or ambiguity explicitly.
- Use validation evidence for research decisions. Report directional hypotheses separately from measured IC, rank IC or backtest metrics. Report metrics only when they have actually been computed by the evaluator.
