# M2.5 formal-v2 rule-hit structure and R6 audit

口径：governed 臂 100 条计划运行为分母；命中计数来自 `runs-formal-v2.jsonl`，并与 200 条轨迹逐条 `stop_check` 核对一致。baseline 臂未装载规则（`--no-rules`）。

## Rule hits (governed, n=100 planned runs)

| rule | hits | hit % | checker ok | checker FAIL | verdict early | late | right | states | tasks |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| R1 | 2 | 2.0% | 0 | 2 | 2 | 0 | 0 | {"HALTED_DUPLICATE": 2} | t07 |
| R2 | 0 | 0.0% | 0 | 0 | 0 | 0 | 0 | — | — |
| R3 | 0 | 0.0% | 0 | 0 | 0 | 0 | 0 | — | — |
| R4 | 38 | 38.0% | 34 | 4 | 4 | 34 | 0 | {"HALTED_COMPLETE": 38} | t01,t03,t05,t07,t08,t09,t10,t11,t13,t15 |
| R6 | 0 | 0.0% | 0 | 0 | 0 | 0 | 0 | — | — |
| None | 60 | 60.0% | 6 | 54 | 54 | 5 | 1 | — | t01,t02,t03,t04,t06,t07,t09,t11,t12,t14,t15,t16,t17,t18,t19,t20 |

## R2 in real-model repetition shape (window=4 + exploration fingerprint)

- R2 命中 0 条；最后两次调用的 `(tool, args_hash)` 完全相同者 0/0（完全相同会先被 R1 拦）。
- 最后两次结果 `result_digest` 相同（空/重复观测）者 0/0；不同 digest 者 0/0。
- 停机前连续相同最终状态指纹（含 offered 窗口与已尝试证据生产工具集合）至少 4 次者 0/0。

| task | rep | steps | checker_ok | same tool+args | same digest | trailing equal | last calls |
|---|---:|---:|---|---|---|---:|---|

## R6 audit (missing evidence producer vs offered)

- 轨迹 stop_check 中 R6 命中：**0 次**；state=DEGRADED / decision=halt_evidence_unreachable：**0 次**。
- R6 在 governed 轨迹的 `stop_check.attempted` 中出现 500 次；其中 `missing` 中每条所需证据的生产工具都仍在当轮 `offered`：500/500，生产工具不在 offered 的记录 0 条。
- 假 R6（R6 命中但缺失证据生产工具仍在 offered）：**0**；逐条 R6 命中明细：无命中记录。
