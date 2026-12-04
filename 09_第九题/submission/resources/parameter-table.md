# 参数决策表

工作表可用 Markdown 维护。正式输出字段和文件依原契约。先逐项保留候选，再记采用依据。将生效值落到正文相应的动作，同步核对译文和结构化值。

| 原字段 | 原值和单位 | 对象/阶段 | 运行、组、版本、划分 | 状态 | 原件与摘录 | 正文 |
|---|---|---|---|---|---|---|
| `threshold` | `40 mV` | RMS 筛选 / evaluation | E17 / A / 2.4.1 / test | configured，后有覆写 | run.txt L2 `status=configured … threshold=40 mV` | 工作记录 |
| `threshold` | `35 mV` | RMS 筛选 / evaluation | E17 / A / 2.4.1 / test | effective | run.txt L3 `status=effective … threshold=35 mV`，登记见 registry.json#/entries/0 | §2.1 |
| `threshold` | `35 mV` | RMS 筛选 / pilot | P02 / A / 2.4.1 / validation | effective，先导 | run.txt L1 | 先导证据 |

相同参数出现不同单位时保留原词形，另记换算公式。多个同条件一手生效值保留多行并给共同待核项。外部基线不沿用主实验的默认参数。
