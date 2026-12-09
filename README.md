# OpenHands 量化因子研究

本项目用 **OpenHands** 在日频价量数据上自动提出、实现和筛选量化因子。OpenHands 负责研究流程和 agent 协作，Qlib 负责沪深 300 回测，Microsoft RD-Agent 提供基础配置和回测模板。

## 实验设计

1. **生成候选因子**。Agent 提出研究假设，用 Python 实现因子。多 agent 模式由协调者把假设、实现和反馈分派给独立的会话。
2. **按验证集筛选**。评估程序检查加入更晚数据后历史因子值是否发生变化。限时搜索按验证集的日均截面 Rank IC 排序，候选至少要有 20 个有效验证日。
3. **留出集回测**。限时搜索结束后，用排名第一的候选与 Alpha20 基线做一次 Qlib 对照。两组使用相同的 LightGBM 参数、数据切分、交易策略和成本设置，候选组额外加入所选因子。

验证集 Rank IC 使用可用的价量股票面板，留出集回测使用 Qlib 的沪深 300 股票池。

## 运行 OpenHands

按 [OpenHands 运行指南](rdagent/scenarios/qlib/openhands/README.md) 配置独立的 Python 3.12 环境、LiteLLM 代理、OHLCV 数据和 Qlib 容器。然后在仓库根目录的 RD-Agent 环境中运行：

```bash
# 单个因子实验
rdagent fin_factor --openhands --loop-n 1

# 单 agent 搜索一小时
python -m rdagent.scenarios.qlib.openhands.experiment --research-seconds 3600

# 多 agent 搜索一小时
python -m rdagent.scenarios.qlib.openhands.experiment --research-seconds 3600 --multi-agent
```

每次运行会把研究记录、候选代码、验证结果、回测结果和会话轨迹写入 `log/openhands/` 下的独立目录。

## 研究代码

| 文件 | 职责 |
| --- | --- |
| [experiment.py](rdagent/scenarios/qlib/openhands/experiment.py) | 实验入口、时间预算、候选排序和留出集回测调度 |
| [runner.py](rdagent/scenarios/qlib/openhands/runner.py) | OpenHands 会话、agent 分工和轨迹记录 |
| [evaluate.py](rdagent/scenarios/qlib/openhands/evaluate.py) | 因子校验、Rank IC 计算和 Qlib 回测 |
| [orchestrator/](rdagent/scenarios/qlib/openhands/orchestrator/) | 多 agent 协调者的工作说明 |

## 上游与许可

本项目基于 [Microsoft RD-Agent v1.0.0](https://github.com/microsoft/RD-Agent/tree/v1.0.0)。原生 `fin_factor`、`fin_model` 和 `fin_quant` 的用法见 [上游 README](README.upstream.md)。项目采用 [MIT 许可证](LICENSE)。
