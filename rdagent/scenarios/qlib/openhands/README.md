# OpenHands for Qlib factor research

Run from the RD-Agent repository root. One OpenHands conversation generates a hypothesis, implements the factor, interprets numeric validation and Qlib results, and writes the conclusion. Both arms use the existing combined-factor Qlib template with common Alpha20 features, preprocessing, LightGBM parameters, label, dates, strategy and costs. The candidate arm additionally loads the factor.

Create the separate Python 3.12 environment for OpenHands.

```bash
uv venv --python 3.12 .venv-openhands
uv pip install --python .venv-openhands/bin/python -r requirements/openhands-factor.txt
```

Set `DEEPSEEK_API_KEY` to your DeepSeek key and `LITELLM_MASTER_KEY` to a proxy key you choose, then start the loopback proxy. The proxy runs in its own environment because its dependencies differ from those of the SDK tools.

```bash
LITELLM_LOCAL_MODEL_COST_MAP=True uvx --python 3.12 --from 'litellm[proxy]==1.108.3' --with 'httpx[socks]' litellm \
  --config rdagent/scenarios/qlib/openhands/litellm.yaml --host 127.0.0.1 --port 4011
```

In the RD-Agent environment, export `RDAGENT_OPENHANDS_PROXY_KEY` with the same value as the proxy's master key. Set `RDAGENT_FACTOR_DATA` to the full OHLCV HDF5 input, `RDAGENT_QLIB_DATA` to the corresponding Qlib `cn_data` directory, and `RDAGENT_QLIB_IMAGE` to an installed RD-Agent Qlib image with `qrun`, pandas, PyTables and Parquet support.

```bash
rdagent fin_factor --openhands --loop-n 1
```

An editable installation can also launch the experiment with `python -m rdagent.scenarios.qlib.openhands.experiment`. Both entries support `--brief`. The date split comes from the existing `QLIB_FACTOR_*` settings.

For a one-hour search, run `python -m rdagent.scenarios.qlib.openhands.experiment --research-seconds 3600`. The agent proposes and validates multiple candidates. The harness archives candidates with at least 20 eligible validation days, ranks them by mean daily validation Rank IC, and runs the single holdout comparison after the search. The raw factor Rank IC uses the available OHLCV stock panel. The fixed-model holdout uses the Qlib CSI300 universe.

Add `--multi-agent` to the one-hour command to use the native OpenHands `TaskToolSet`. The orchestrator delegates hypothesis generation, implementation, and feedback to separate conversations, using the role instructions in the corresponding directories. It chooses the next assignment and runs the deterministic validation. The coordinator's events are in `trajectory.jsonl`, and individual delegated conversations are in `subagents.jsonl`. The shared evaluation and holdout rules apply to both modes.

Set `RDAGENT_OPENHANDS_MODEL=rdagent-deepseek-max` to use DeepSeek Flash's `max` reasoning effort with the supplied proxy configuration. The proxy route forwards it via `extra_body`. Omit `--multi-agent` for the single-agent comparison.

Use `--no-continue --request-timeout 600` for a single continuous search with a longer LLM request timeout. The SDK can retry a failed request within that conversation. The runner sends one instruction and does not send continuation prompts. If a request exhausts its timeout retries, the harness can still evaluate the best archived candidate after the cutoff.

`RDAGENT_OPENHANDS_PROXY_URL` defaults to `http://127.0.0.1:4011`, `RDAGENT_OPENHANDS_MODEL` to the proxy alias `rdagent-deepseek`, and `RDAGENT_OPENHANDS_PYTHON` to `.venv-openhands/bin/python`. To use an existing proxy, configure `LITELLM_PROXY_API_BASE` and `LITELLM_PROXY_API_KEY` and set `RDAGENT_OPENHANDS_MODEL` to its DeepSeek route. The example proxy uses DeepSeek Flash with thinking enabled and the provider's default effort. A replacement route needs to support Chat Completions tool calls and preserve `reasoning_content` on assistant messages.

Under `log/openhands/factor-*/`, the `workspace/` contains the rendered instruction, hypothesis, implementation, validation evidence, backtest evidence and report. The run directory also contains `trajectory.jsonl` (message, action and observation events), `runner.log` and the evaluation artifacts. The local agent terminal runs with the current user's permissions. Factor and Qlib execution tools use separate Docker runs with networking disabled and market data mounted read-only.
