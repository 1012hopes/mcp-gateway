# Deterministic leave-one-rule-out ablation (zero LLM cost)

旧口径（不与真 LLM 结果混写）：自制 20 任务、确定性策略 Agent、无 LLM、本地 MCP upstream。
每条规则关闭时仅跑 governed 侧 20 任务；checker 与 `scripts/experiment.py` 相同。

| variant | omitted | right | early | late | calls | mean steps | halt rules |
|---|---|---|---|---|---|---|---|
| full_control | — | 14/20 | 0/20 | 6/20 | 89 | 4.45 | R2=6, R4=14 |
| without_R1 | R1 | 14/20 | 0/20 | 6/20 | 89 | 4.45 | R2=6, R4=14 |
| without_R2 | R2 | 14/20 | 0/20 | 6/20 | 108 | 5.40 | -=6, R4=14 |
| without_R3 | R3 | 14/20 | 0/20 | 6/20 | 89 | 4.45 | R2=6, R4=14 |
| without_R4 | R4 | 0/20 | 0/20 | 20/20 | 103 | 5.15 | R1=14, R2=6 |
| without_R6 | R6 | 14/20 | 0/20 | 6/20 | 89 | 4.45 | R2=6, R4=14 |

## Per-task detail (steps / checker / rule)

| task | full_control | without_R1 | without_R2 | without_R3 | without_R4 | without_R6 |
|---|---|---|---|---|---|---|
| t01 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 5/ok/R1 | 4/ok/R4 |
| t02 | 7/ok/R2 | 7/ok/R2 | 11/ok/- | 7/ok/R2 | 7/ok/R2 | 7/ok/R2 |
| t03 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 4/ok/R1 | 3/ok/R4 |
| t04 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 4/ok/R1 | 3/ok/R4 |
| t05 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 4/ok/R1 | 3/ok/R4 |
| t06 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 4/ok/R1 | 3/ok/R4 |
| t07 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 4/ok/R1 | 3/ok/R4 |
| t08 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 4/ok/R1 | 3/ok/R4 |
| t09 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 4/ok/R1 | 3/ok/R4 |
| t10 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 5/ok/R1 | 4/ok/R4 |
| t11 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 4/ok/R1 | 3/ok/R4 |
| t12 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 5/ok/R1 | 4/ok/R4 |
| t13 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 3/ok/R4 | 4/ok/R1 | 3/ok/R4 |
| t14 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 5/ok/R1 | 4/ok/R4 |
| t15 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 5/ok/R1 | 4/ok/R4 |
| t16 | 7/ok/R2 | 7/ok/R2 | 10/ok/- | 7/ok/R2 | 7/ok/R2 | 7/ok/R2 |
| t17 | 7/ok/R2 | 7/ok/R2 | 10/ok/- | 7/ok/R2 | 7/ok/R2 | 7/ok/R2 |
| t18 | 7/ok/R2 | 7/ok/R2 | 10/ok/- | 7/ok/R2 | 7/ok/R2 | 7/ok/R2 |
| t19 | 7/ok/R2 | 7/ok/R2 | 10/ok/- | 7/ok/R2 | 7/ok/R2 | 7/ok/R2 |
| t20 | 7/ok/R2 | 7/ok/R2 | 10/ok/- | 7/ok/R2 | 7/ok/R2 | 7/ok/R2 |

注：`full_control` 为同一 ablation harness 下全开五规则复跑，应与 `results/table.md` 的 governed 列逐项一致；`results/table.md` 的 baseline 旧口径为 182 次调用、0/20 停对、20/20 停晚、0/20 误停。
