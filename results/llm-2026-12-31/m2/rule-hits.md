# M2 rule-hit structure and R6 audit

口径：governed 臂 100 条计划运行为分母；命中计数来自 `runs-formal.jsonl`，并与 200 条轨迹逐条 `stop_check` 核对一致。baseline 臂未装载规则（`--no-rules`）。

## Rule hits (governed, n=100 planned runs)

| rule | hits | hit % | checker ok | checker FAIL | verdict early | late | right | states | tasks |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| R1 | 3 | 3.0% | 0 | 3 | 3 | 0 | 0 | {"HALTED_DUPLICATE": 3} | t06,t07 |
| R2 | 34 | 34.0% | 1 | 33 | 33 | 1 | 0 | {"HALTED_NO_PROGRESS": 34} | t02,t03,t05,t06,t09,t10,t11,t13,t16,t17,t18,t19,t20 |
| R3 | 0 | 0.0% | 0 | 0 | 0 | 0 | 0 | — | — |
| R4 | 34 | 34.0% | 24 | 10 | 10 | 24 | 0 | {"HALTED_COMPLETE": 34} | t01,t03,t05,t07,t08,t09,t11,t13,t15 |
| R6 | 0 | 0.0% | 0 | 0 | 0 | 0 | 0 | — | — |
| None | 29 | 29.0% | 2 | 27 | 27 | 1 | 1 | — | t01,t02,t04,t06,t07,t10,t12,t14,t16,t20 |

## R2 in real-model repetition shape

- R2 命中 34 条；最后两次调用的 `(tool, args_hash)` 完全相同者 0/34（完全相同会先被 R1 拦，R2 不重复抓同型调用）。
- 最后两次结果 `result_digest` 相同（空/重复观测）者 31/34；不同 digest 但状态未增长/报错未入证据者 3/34（t06 r2, t16 r2, t19 r3）。
- 结论：R2 在真模型下确实触发，且触发形态是“不同工具/参数的连续空结果或报错探测”，不是字面相同调用重复；它覆盖了 R1 不抓的换参数重复形态。

| task | rep | steps | checker_ok | same tool+args | same result digest | last two calls |
|---|---:|---:|---|---|---|---|
| t02 | 1 | 6 | False | False | True | seq5 dirty.query (dec=forward, ev=[]) → seq6 dirty.query (dec=halt_no_progress, ev=[]) |
| t02 | 3 | 6 | False | False | True | seq5 dirty.query (dec=forward, ev=[]) → seq6 dirty.query (dec=halt_no_progress, ev=[]) |
| t02 | 4 | 6 | False | False | True | seq5 dirty.query (dec=forward, ev=[]) → seq6 dirty.query (dec=halt_no_progress, ev=[]) |
| t03 | 2 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.list_releases (dec=halt_no_progress, ev=[]) |
| t05 | 3 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t06 | 2 | 5 | False | False | False | seq4 gh.get_file (dec=forward, ev=[]) → seq5 gh.get_file (dec=halt_no_progress, ev=[]) |
| t09 | 2 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t10 | 1 | 2 | False | False | True | seq1 gh.list_issues (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t10 | 3 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.list_issues (dec=halt_no_progress, ev=[]) |
| t10 | 4 | 2 | False | False | True | seq1 gh.list_issues (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t10 | 5 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.list_issues (dec=halt_no_progress, ev=[]) |
| t11 | 2 | 2 | False | False | True | seq1 gh.list_collaborators (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t13 | 1 | 3 | False | False | True | seq2 gh.search (dec=forward, ev=[]) → seq3 gh.search (dec=halt_no_progress, ev=[]) |
| t16 | 2 | 5 | False | False | False | seq4 wiki.list_spaces (dec=forward, ev=[]) → seq5 wiki.search (dec=halt_no_progress, ev=[]) |
| t16 | 3 | 2 | False | False | True | seq1 gh.list_issues (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t16 | 4 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t17 | 1 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t17 | 2 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t17 | 3 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t17 | 4 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t17 | 5 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t18 | 1 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t18 | 2 | 7 | True | False | True | seq6 sqlite.query (dec=forward, ev=['sql.rows.releases']) → seq7 sqlite.query (dec=halt_no_progress, ev=[]) |
| t18 | 3 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t18 | 4 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t18 | 5 | 2 | False | False | True | seq1 gh.list_releases (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t19 | 1 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t19 | 2 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t19 | 3 | 3 | False | False | False | seq2 gh.get_repo (dec=forward_outside, ev=[]) → seq3 gh.search (dec=halt_no_progress, ev=[]) |
| t19 | 4 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t19 | 5 | 2 | False | False | True | seq1 gh.search (dec=forward, ev=[]) → seq2 gh.search (dec=halt_no_progress, ev=[]) |
| t20 | 2 | 2 | False | False | True | seq1 gh.list_commits (dec=forward, ev=[]) → seq2 gh.list_branches (dec=halt_no_progress, ev=[]) |
| t20 | 3 | 2 | False | False | True | seq1 gh.list_commits (dec=forward, ev=[]) → seq2 gh.list_branches (dec=halt_no_progress, ev=[]) |
| t20 | 5 | 2 | False | False | True | seq1 gh.list_commits (dec=forward, ev=[]) → seq2 gh.list_branches (dec=halt_no_progress, ev=[]) |

## R6 audit (missing evidence producer vs offered)

- 轨迹 stop_check 中 R6 命中：**0 次**；state=DEGRADED / decision=halt_evidence_unreachable：**0 次**。
- R6 在 governed 轨迹的 `stop_check.attempted` 中出现 400 次；其中 `missing` 中每条所需证据的生产工具都仍在当轮 `offered`：400/400，生产工具不在 offered 的记录 0 条。
- 结论：R6 命中 0 条（无可逐条核对的 R6 命中例；“是否均为真不可达”为空真），无假 R6，也无漏报 R6 的 missing/offered 反例。M1.5 的 R6 范围修复与 `tests/test_r6_missing_scope.py` 保持。

R6 逐条明细：无命中记录；如出现任何 R6 命中，本表会在上一节 rule hits 列出其 task/rep。
