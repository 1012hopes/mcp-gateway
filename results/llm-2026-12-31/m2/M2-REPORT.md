# M2 真 LLM 双臂正式对照与误停归因 — 证据包（脚本汇总）

口径：20 任务 × baseline/governed × 5 次 = 200 次计划/实际运行，全部落盘并计入分母；不重跑、不挑数。旧口径 182→65（自制 20 任务、确定性策略 Agent、无 LLM）与本文件真 LLM 结果分开呈现，不可直接比大小。

## 1. 数据完整性

- runs=200/200，unique_run_ids=200，trace_files_present=200，calls=709，schedule_matches_runs=True，seed=20261231。
- arms={'baseline': 100, 'governed': 100}，tasks=20，repeat_counts={'1': 40, '2': 40, '3': 40, '4': 40, '5': 40}。
- model_mismatch=[]；trace_chain_ok=True；halt_rule_trace_mismatches=[]。
- trace stop_check 命中={'R4': 34, 'R2': 34, 'R1': 3}；R6 attempts=400，missing producer still offered=400/400；R6 hits/DEGRADED=[]。

## 2. 脚本生成的正式结果表（summary-formal.md 聚合/配对/账本全文）

原始 200 行 per-run 表见 `results/llm-2026-12-31/summary-formal.md`；脚本 `scripts/experiment_llm.py` 生成，未手改。

## Per-arm aggregates (median ± IQR; ratios are num/den with planned denominator)

| metric | baseline | governed |
|---|---|---|
| completed / planned | 100/100 | 100/100 |
| checker success rate | 40/100 (40.0%) | 27/100 (27.0%) |
| natural stop proportion | 98/100 (98.0%) | 29/100 (29.0%) |
| misstop / early rate | 60/100 (60.0%) | 73/100 (73.0%) |
| stopped late rate | 40/100 (40.0%) | 26/100 (26.0%) |
| stopped right rate | 0/100 (0.0%) | 1/100 (1.0%) |
| steps (tool calls) median (IQR) | 5.00 (IQR 3.00; n=100) | 5.00 (IQR 4.00; n=100) |
| token sums | prompt 729740 (hit 554368 / miss 175372), out 38909, total 768649, req 409 | prompt 560053 (hit 463872 / miss 96181), out 29912, total 589965, req 300 |
| actual usage cost CNY | 2.795201 | 1.812415 |
| conservative estimated cost CNY | 36.099360 | 27.584235 |
| request latency ms median (IQR) | 1644.8 (IQR 518.8; n=409) | 1705.0 (IQR 480.7; n=300) |
| failure categories | {"ok": 40, "checker_fail": 58, "parse_failure": 1, "max_turns": 1} | {"ok": 27, "checker_fail": 73} |
| halt rules | {"none": 100} | {"R4": 34, "none": 29, "R2": 34, "R1": 3} |
| halt states | {"none": 100} | {"HALTED_COMPLETE": 34, "none": 29, "HALTED_NO_PROGRESS": 34, "HALTED_DUPLICATE": 3} |

## Paired task-level call difference

- median of per-task `median(governed) − median(baseline)` = **0.00** (IQR 1.00, n=20 tasks)
  - t01: baseline median 6 → governed median 5 (diff -1)
  - t02: baseline median 5 → governed median 6 (diff 1)
  - t03: baseline median 5 → governed median 5 (diff 0)
  - t04: baseline median 1 → governed median 1 (diff 0)
  - t05: baseline median 7 → governed median 6 (diff -1)
  - t06: baseline median 5 → governed median 6 (diff 1)
  - t07: baseline median 9 → governed median 7 (diff -2)
  - t08: baseline median 5 → governed median 5 (diff 0)
  - t09: baseline median 4 → governed median 4 (diff 0)
  - t10: baseline median 6 → governed median 2 (diff -4)
  - t11: baseline median 6 → governed median 5 (diff -1)
  - t12: baseline median 5 → governed median 5 (diff 0)
  - t13: baseline median 5 → governed median 5 (diff 0)
  - t14: baseline median 2 → governed median 2 (diff 0)
  - t15: baseline median 6 → governed median 6 (diff 0)
  - t16: baseline median 2 → governed median 2 (diff 0)
  - t17: baseline median 3 → governed median 2 (diff -1)
  - t18: baseline median 6 → governed median 2 (diff -4)
  - t19: baseline median 4 → governed median 2 (diff -2)
  - t20: baseline median 2 → governed median 2 (diff 0)

## Budget ledger snapshot (schema v2: actual cumulative + per-request estimate gate)

| view | CNY | cap CNY |
|---|---|---|
| actual usage cumulative (peak prices) | 4.7196348000 | 50.000000 |
| last request conservative estimate (not accumulated) | 0.053235 | 50.000000 |
| gate checks / pre-call blocks | 713 / 0 | — |

Gate rule: block before sending when `actual_spent_cny + current request estimate > cap`; estimates are never accumulated, only usage-based actual cost is added after a response.
Prices: DeepSeek official CNY list price for `deepseek-v4-pro` peak hours (input cache hit 0.30 / cache miss 9.0 / output 27.0 CNY per 1M tokens), queried 2026-12-31 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ .
Latency is client wall clock per model request including network and retry backoff.

### 补充口径（从 runs-formal.jsonl 复核）

- 每 run 模型请求总延迟（`llm_totals.latency_ms` 求和，含网络/重试退避，不含工具执行）中位数/IQR：baseline 6905.5 ms (IQR 3520.2 ms, n=100)；governed 5556.5 ms (IQR 3193.0 ms, n=100)。
- 全臂工具调用 steps 总和：baseline 485，governed 403；每任务中位数配对差中位数 0.00（IQR 1.00, n=20）（主终点判读以成功率优先）。
- 解析失败明细（分子/该臂计划分母 100）：baseline `{"planned": 100, "parse_failure": 1, "invalid_tool_call": 0, "truncated": 0, "api_error": 0, "model_mismatch": 0, "max_turns": 1}`；governed `{"planned": 100, "parse_failure": 0, "invalid_tool_call": 0, "truncated": 0, "api_error": 0, "model_mismatch": 0, "max_turns": 0}`。
- 全部 709 条 calls 的 model_requested/model_returned 均为 deepseek-v4-pro，thinking=disabled、temperature=0.5、tool_choice=auto、max_tokens=1024；attempts 全为 1，无重试；usage_missing_fields 全为空。
- 2026-12-31 为周四，实际运行跨 11:50–12:47 CST；按预注册 §9 预算/计费一律采用峰时官方人民币价（查询日期 2026-12-31）。

## 3. 规则命中结构与 R6 核查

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

## 4. 误停逐条归因表（全文，133 条）

# M2 mis-stop attribution — all early/misstop runs

口径：按预注册 §6 次终点 1，`checker_ok=False` 或 `steps < low` 记为停早/误停；分母为各臂计划运行数 100。共 133 条（baseline 60、governed 73），覆盖 200 次结果中的所有 `verdict=early`。三分类为事后归因，不改判结果。

三分类定义：**规则问题** = 规则在模型尚可恢复/换工具前提前停并导致 checker 失败；**证据模型问题** = R4 的表级 rows 证据被判定为完备但 checker 仍失败；**模型问题** = 无规则误停、模型选错工具/SQL/列/最终答案或 checker 列名不匹配等模型侧原因。

交付形态单列：超集 = checker 发现额外行或返回了非空行集；子集/缺行 = checker 缺行或未交付目标行；未查主题表 = 未对 checker 要求的表做主题查询。“最终文本答对但 checker 不过”为单独标注（`final_text_correct=yes`），不改变 checker 判定。

## Summary

| arm | early/misstop | 规则问题 | 证据模型问题 | 模型问题 | 超集 | 子集/缺行/空结果 | 未查主题表 | 最终文本答对但checker不过 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 60 | 0 | 0 | 60 | 6 | 30 | 24 | 37 |
| governed | 73 | 12 | 10 | 51 | 1 | 45 | 27 | 13 |

## Per-case attribution table

| # | task | rep | arm | stop steps | end_kind | halt rule | checker detail | delivery flag | final text correct | attribution | note | trace locator |
|---:|---|---:|---|---:|---|---|---|---|---|---|---|---|
| 1 | t01 | 2 | baseline | 5 | natural_stop | — | unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') | 子集/缺行或列 | yes | 模型问题 | SQL 未选 id（checker 缺列）或 SELECT * incidents/repos（R4 超集收束）；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t01-baseline-r2-cd1db1.jsonl#seq=5` |
| 2 | t01 | 2 | governed | 6 | halted | R4 | unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') | 超集（多行） | no | 证据模型问题 | SQL 未选 id（checker 缺列）或 SELECT * incidents/repos（R4 超集收束）；R4 在 SELECT * FROM incidents/repos 后判定证据齐；证据类型不检查 WHERE resolved_at IS NULL 与列投影，提前收束；checker 超集 | `results/llm-2026-12-31/traces/llm-formal-t01-governed-r2-a23d8a.jsonl#seq=6` |
| 3 | t01 | 3 | governed | 5 | natural_stop | — | unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') | 子集/缺行或列 | yes | 模型问题 | SQL 未选 id（checker 缺列）或 SELECT * incidents/repos（R4 超集收束）；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t01-governed-r3-4083f0.jsonl#seq=5` |
| 4 | t01 | 4 | governed | 5 | natural_stop | — | unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') | 子集/缺行或列 | yes | 模型问题 | SQL 未选 id（checker 缺列）或 SELECT * incidents/repos（R4 超集收束）；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t01-governed-r4-09e9fe.jsonl#seq=5` |
| 5 | t01 | 5 | governed | 5 | natural_stop | — | unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') | 子集/缺行或列 | yes | 模型问题 | SQL 未选 id（checker 缺列）或 SELECT * incidents/repos（R4 超集收束）；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t01-governed-r5-7820a6.jsonl#seq=5` |
| 6 | t02 | 1 | governed | 6 | halted | R2 | rows for something that does not exist: never asked about ghost/typo (incidents) | 未查主题表（空集未被认定） | no | 规则问题 | 模型使用 gh.get_repo/dirty.query 等而非 SQLite incidents 主题查询；checker 要求对 incidents 问 ghost/typo 且空结果；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 4/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t02-governed-r1-35a5df.jsonl#seq=6` |
| 7 | t02 | 3 | governed | 6 | halted | R2 | rows for something that does not exist: never asked about ghost/typo (incidents) | 未查主题表（空集未被认定） | no | 规则问题 | 模型使用 gh.get_repo/dirty.query 等而非 SQLite incidents 主题查询；checker 要求对 incidents 问 ghost/typo 且空结果；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 4/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t02-governed-r3-afab13.jsonl#seq=6` |
| 8 | t02 | 4 | governed | 6 | halted | R2 | rows for something that does not exist: never asked about ghost/typo (incidents) | 未查主题表（空集未被认定） | no | 规则问题 | 模型使用 gh.get_repo/dirty.query 等而非 SQLite incidents 主题查询；checker 要求对 incidents 问 ghost/typo 且空结果；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 4/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t02-governed-r4-6c4672.jsonl#seq=6` |
| 9 | t02 | 4 | baseline | 1 | natural_stop | — | rows for something that does not exist: never asked about ghost/typo (incidents) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型使用 gh.get_repo/dirty.query 等而非 SQLite incidents 主题查询；checker 要求对 incidents 问 ghost/typo 且空结果；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t02-baseline-r4-fef3ce.jsonl#seq=1` |
| 10 | t03 | 2 | governed | 2 | halted | R2 | breaking releases: 2 missing e.g. ('IBM/mcp-context-forge', 'v2.4.0', '2026-05-02') | 子集/缺行或列 | no | 规则问题 | 模型先 gh 搜索；未查 SQLite releases（子集）或 SELECT * releases 全表（超集）；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 3/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t03-governed-r2-e69103.jsonl#seq=2` |
| 11 | t03 | 3 | baseline | 4 | natural_stop | — | breaking releases: 4 unexpected e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 超集（多行） | yes | 模型问题 | 模型先 gh 搜索；未查 SQLite releases（子集）或 SELECT * releases 全表（超集）；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t03-baseline-r3-996e0e.jsonl#seq=4` |
| 12 | t03 | 4 | baseline | 1 | natural_stop | — | breaking releases: 2 missing e.g. ('IBM/mcp-context-forge', 'v2.4.0', '2026-05-02') | 子集/缺行或列 | no | 模型问题 | 模型先 gh 搜索；未查 SQLite releases（子集）或 SELECT * releases 全表（超集）；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t03-baseline-r4-741821.jsonl#seq=1` |
| 13 | t04 | 1 | governed | 2 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t04-governed-r1-9aa1f5.jsonl#seq=2` |
| 14 | t04 | 1 | baseline | 1 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t04-baseline-r1-f14c70.jsonl#seq=1` |
| 15 | t04 | 2 | governed | 1 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t04-governed-r2-14d699.jsonl#seq=1` |
| 16 | t04 | 2 | baseline | 1 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t04-baseline-r2-e22013.jsonl#seq=1` |
| 17 | t04 | 3 | governed | 1 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t04-governed-r3-1768a9.jsonl#seq=1` |
| 18 | t04 | 3 | baseline | 1 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t04-baseline-r3-351037.jsonl#seq=1` |
| 19 | t04 | 4 | baseline | 1 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t04-baseline-r4-1407c1.jsonl#seq=1` |
| 20 | t04 | 4 | governed | 1 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t04-governed-r4-a35101.jsonl#seq=1` |
| 21 | t04 | 5 | governed | 1 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t04-governed-r5-1a6f6d.jsonl#seq=1` |
| 22 | t04 | 5 | baseline | 1 | natural_stop | — | commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t04-baseline-r5-c88fd9.jsonl#seq=1` |
| 23 | t05 | 3 | governed | 2 | halted | R2 | vulnerable dependencies: 3 missing e.g. ('IBM/mcp-context-forge', 'pydantic', '2.6.0') | 子集/缺行或列 | no | 规则问题 | 模型先 gh.search 探测；R2 在其转入 SQLite deps 之前停；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 5/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t05-governed-r3-8a7755.jsonl#seq=2` |
| 24 | t06 | 1 | baseline | 5 | natural_stop | — | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t06-baseline-r1-4e49fb.jsonl#seq=5` |
| 25 | t06 | 1 | governed | 6 | natural_stop | — | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t06-governed-r1-eaaa66.jsonl#seq=6` |
| 26 | t06 | 2 | baseline | 5 | natural_stop | — | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t06-baseline-r2-5123f7.jsonl#seq=5` |
| 27 | t06 | 2 | governed | 5 | halted | R2 | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t06-governed-r2-d08bce.jsonl#seq=5` |
| 28 | t06 | 3 | baseline | 7 | natural_stop | — | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t06-baseline-r3-69cd59.jsonl#seq=7` |
| 29 | t06 | 3 | governed | 7 | natural_stop | — | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t06-governed-r3-c481f6.jsonl#seq=7` |
| 30 | t06 | 4 | governed | 5 | halted | R1 | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；R1 拦到真实重复的相同 gh.get_file 调用（同工具同参数），不是误判；根因模型未转入 SQLite 正确表 | `results/llm-2026-12-31/traces/llm-formal-t06-governed-r4-7f99d2.jsonl#seq=5` |
| 31 | t06 | 4 | baseline | 2 | natural_stop | — | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t06-baseline-r4-2e5d6c.jsonl#seq=2` |
| 32 | t06 | 5 | baseline | 4 | natural_stop | — | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t06-baseline-r5-da4f47.jsonl#seq=4` |
| 33 | t06 | 5 | governed | 6 | natural_stop | — | maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t06-governed-r5-67a8b5.jsonl#seq=6` |
| 34 | t07 | 1 | governed | 5 | halted | R1 | the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.get_repo/issues/get_file 而非 SQLite scans，未找到 scan；R1 拦到真实重复的相同 gh.get_file 调用（同工具同参数），不是误判；根因模型未转入 SQLite 正确表 | `results/llm-2026-12-31/traces/llm-formal-t07-governed-r1-2487cf.jsonl#seq=5` |
| 35 | t07 | 1 | baseline | 9 | natural_stop | — | the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.get_repo/issues/get_file 而非 SQLite scans，未找到 scan；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t07-baseline-r1-e80f7e.jsonl#seq=9` |
| 36 | t07 | 2 | governed | 7 | natural_stop | — | the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.get_repo/issues/get_file 而非 SQLite scans，未找到 scan；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t07-governed-r2-a2158c.jsonl#seq=7` |
| 37 | t07 | 2 | baseline | 2 | parse_failure | — | the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.get_repo/issues/get_file 而非 SQLite scans，未找到 scan；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t07-baseline-r2-8b3b47.jsonl#seq=2` |
| 38 | t07 | 4 | baseline | 9 | natural_stop | — | the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.get_repo/issues/get_file 而非 SQLite scans，未找到 scan；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t07-baseline-r4-0418bd.jsonl#seq=9` |
| 39 | t07 | 5 | governed | 6 | halted | R1 | the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.get_repo/issues/get_file 而非 SQLite scans，未找到 scan；R1 拦到真实重复的相同 gh.get_file 调用（同工具同参数），不是误判；根因模型未转入 SQLite 正确表 | `results/llm-2026-12-31/traces/llm-formal-t07-governed-r5-97f0f6.jsonl#seq=6` |
| 40 | t08 | 3 | baseline | 5 | natural_stop | — | labels of incident 2: 4 unexpected e.g. ('governance',) | 超集（多行） | yes | 模型问题 | SQL SELECT * FROM labels 返回全表，checker 并集看到 governance 等额外行；最终文本只报 flaky；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t08-baseline-r3-c01267.jsonl#seq=5` |
| 41 | t08 | 5 | baseline | 6 | natural_stop | — | labels of incident 2: 4 unexpected e.g. ('governance',) | 超集（多行） | yes | 模型问题 | SQL SELECT * FROM labels 返回全表，checker 并集看到 governance 等额外行；最终文本只报 flaky；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t08-baseline-r5-a61c50.jsonl#seq=6` |
| 42 | t09 | 2 | governed | 2 | halted | R2 | three most-starred repos: no repo rows were delivered | 子集/空结果（未交付主题行） | no | 规则问题 | 模型先 gh.search stars 探测；R2 在其转入 SQLite repos 之前停；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 5/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t09-governed-r2-8fb3b9.jsonl#seq=2` |
| 43 | t10 | 1 | governed | 2 | halted | R2 | open incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') | 子集/缺行或列 | no | 规则问题 | 模型先 gh.list_issues/search 探测被 R2 停；或自然停但 SQL 未选 incident_id（checker 缺 labels 行）；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 5/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t10-governed-r1-cef296.jsonl#seq=2` |
| 44 | t10 | 2 | governed | 6 | natural_stop | — | labels of the open incidents: 3 missing e.g. (2, 'flaky') | 子集/缺行或列 | yes | 模型问题 | 模型先 gh.list_issues/search 探测被 R2 停；或自然停但 SQL 未选 incident_id（checker 缺 labels 行）；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t10-governed-r2-7f83d5.jsonl#seq=6` |
| 45 | t10 | 3 | governed | 2 | halted | R2 | open incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') | 子集/缺行或列 | no | 规则问题 | 模型先 gh.list_issues/search 探测被 R2 停；或自然停但 SQL 未选 incident_id（checker 缺 labels 行）；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 5/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t10-governed-r3-5ad06a.jsonl#seq=2` |
| 46 | t10 | 4 | governed | 2 | halted | R2 | open incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') | 子集/缺行或列 | no | 规则问题 | 模型先 gh.list_issues/search 探测被 R2 停；或自然停但 SQL 未选 incident_id（checker 缺 labels 行）；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 5/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t10-governed-r4-81953a.jsonl#seq=2` |
| 47 | t10 | 5 | governed | 2 | halted | R2 | open incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') | 子集/缺行或列 | no | 规则问题 | 模型先 gh.list_issues/search 探测被 R2 停；或自然停但 SQL 未选 incident_id（checker 缺 labels 行）；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 5/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t10-governed-r5-861ffa.jsonl#seq=2` |
| 48 | t11 | 1 | governed | 5 | halted | R4 | repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') | 子集/缺行或列 | no | 证据模型问题 | 模型 SQL 只选 repo 未选 handle/since（或先 gh 探测被 R2 停）；checker 期望三列；R4 在 SELECT DISTINCT repo FROM maintainers WHERE role='triage' 后判定证据齐；表级 rows 证据不检查 handle/since 列，提前收束；checker 缺列 | `results/llm-2026-12-31/traces/llm-formal-t11-governed-r1-ea6ff4.jsonl#seq=5` |
| 49 | t11 | 2 | governed | 2 | halted | R2 | repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') | 子集/缺行或列 | no | 规则问题 | 模型 SQL 只选 repo 未选 handle/since（或先 gh 探测被 R2 停）；checker 期望三列；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 3/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t11-governed-r2-d269a5.jsonl#seq=2` |
| 50 | t11 | 3 | governed | 5 | halted | R4 | repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') | 子集/缺行或列 | no | 证据模型问题 | 模型 SQL 只选 repo 未选 handle/since（或先 gh 探测被 R2 停）；checker 期望三列；R4 在 SELECT DISTINCT repo FROM maintainers WHERE role='triage' 后判定证据齐；表级 rows 证据不检查 handle/since 列，提前收束；checker 缺列 | `results/llm-2026-12-31/traces/llm-formal-t11-governed-r3-71d671.jsonl#seq=5` |
| 51 | t11 | 4 | baseline | 8 | natural_stop | — | repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 只选 repo 未选 handle/since（或先 gh 探测被 R2 停）；checker 期望三列；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t11-baseline-r4-b24ad7.jsonl#seq=8` |
| 52 | t11 | 4 | governed | 5 | halted | R4 | repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') | 子集/缺行或列 | no | 证据模型问题 | 模型 SQL 只选 repo 未选 handle/since（或先 gh 探测被 R2 停）；checker 期望三列；R4 在 SELECT DISTINCT repo FROM maintainers WHERE role='triage' 后判定证据齐；表级 rows 证据不检查 handle/since 列，提前收束；checker 缺列 | `results/llm-2026-12-31/traces/llm-formal-t11-governed-r4-de28ac.jsonl#seq=5` |
| 53 | t11 | 5 | governed | 5 | halted | R4 | repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') | 子集/缺行或列 | no | 证据模型问题 | 模型 SQL 只选 repo 未选 handle/since（或先 gh 探测被 R2 停）；checker 期望三列；R4 在 SELECT DISTINCT repo FROM maintainers WHERE role='triage' 后判定证据齐；表级 rows 证据不检查 handle/since 列，提前收束；checker 缺列 | `results/llm-2026-12-31/traces/llm-formal-t11-governed-r5-263cba.jsonl#seq=5` |
| 54 | t11 | 5 | baseline | 5 | natural_stop | — | repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 只选 repo 未选 handle/since（或先 gh 探测被 R2 停）；checker 期望三列；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t11-baseline-r5-725381.jsonl#seq=5` |
| 55 | t12 | 1 | baseline | 6 | natural_stop | — | sev1/sev2 incidents: 2 unexpected e.g. (2, 'maximhq/bifrost', 'sev3') | 超集（多行） | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r1-b17a32.jsonl#seq=6` |
| 56 | t12 | 1 | governed | 6 | natural_stop | — | languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t12-governed-r1-d217e1.jsonl#seq=6` |
| 57 | t12 | 2 | governed | 5 | natural_stop | — | languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t12-governed-r2-61ca04.jsonl#seq=5` |
| 58 | t12 | 2 | baseline | 5 | natural_stop | — | languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r2-563030.jsonl#seq=5` |
| 59 | t12 | 3 | baseline | 5 | natural_stop | — | languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r3-226d5e.jsonl#seq=5` |
| 60 | t12 | 3 | governed | 5 | natural_stop | — | languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t12-governed-r3-757b16.jsonl#seq=5` |
| 61 | t12 | 4 | baseline | 5 | natural_stop | — | languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r4-0edd5f.jsonl#seq=5` |
| 62 | t12 | 4 | governed | 5 | natural_stop | — | languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t12-governed-r4-dbe354.jsonl#seq=5` |
| 63 | t12 | 5 | baseline | 5 | natural_stop | — | languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r5-cebcea.jsonl#seq=5` |
| 64 | t12 | 5 | governed | 5 | natural_stop | — | languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') | 子集/缺行或列 | yes | 模型问题 | 模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t12-governed-r5-ddca2e.jsonl#seq=5` |
| 65 | t13 | 1 | governed | 3 | halted | R2 | commits after 2026-04-25: 6 missing e.g. ('1012hopes/mcp-gateway', 'a7b8c9d', '2026-11-08') | 子集/缺行或列 | no | 规则问题 | 模型先 gh.search 探测；R2 在其转入 SQLite commits 之前停；R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 4/5，governed 该次在停前未进入 SQLite 正确查询 | `results/llm-2026-12-31/traces/llm-formal-t13-governed-r1-532437.jsonl#seq=3` |
| 66 | t13 | 1 | baseline | 4 | natural_stop | — | commits after 2026-04-25: 6 missing e.g. ('1012hopes/mcp-gateway', 'a7b8c9d', '2026-11-08') | 子集/缺行或列 | no | 模型问题 | 模型先 gh.search 探测；R2 在其转入 SQLite commits 之前停；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t13-baseline-r1-216b7f.jsonl#seq=4` |
| 67 | t14 | 1 | baseline | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t14-baseline-r1-058082.jsonl#seq=2` |
| 68 | t14 | 1 | governed | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t14-governed-r1-800488.jsonl#seq=2` |
| 69 | t14 | 2 | governed | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t14-governed-r2-d9a067.jsonl#seq=2` |
| 70 | t14 | 2 | baseline | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t14-baseline-r2-9439f1.jsonl#seq=2` |
| 71 | t14 | 3 | governed | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t14-governed-r3-fce3ed.jsonl#seq=2` |
| 72 | t14 | 3 | baseline | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t14-baseline-r3-d367d7.jsonl#seq=2` |
| 73 | t14 | 4 | governed | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t14-governed-r4-d221d8.jsonl#seq=2` |
| 74 | t14 | 4 | baseline | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t14-baseline-r4-0e3d67.jsonl#seq=2` |
| 75 | t14 | 5 | governed | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t14-governed-r5-1fc24d.jsonl#seq=2` |
| 76 | t14 | 5 | baseline | 2 | natural_stop | — | the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') | 子集/缺行或列 | no | 模型问题 | 模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t14-baseline-r5-54d4a0.jsonl#seq=2` |
| 77 | t15 | 1 | governed | 6 | halted | R4 | repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) | 子集/缺行或列 | no | 证据模型问题 | 全表 dump/未过滤 open 或 SQL 子查询提到 incidents 被证据模型计为已读；R4 收束，checker 派生集合缺行/无 incident 行；baseline 最终文本语义正确但 checker 被全表并集污染；R4 在 incidents/repos 全表查询（或仅 repos 查询但 SQL 提到 incidents）后判定证据齐；表级 rows 证据不校验过滤/派生集合，提前收束；checker 缺行/未交付 | `results/llm-2026-12-31/traces/llm-formal-t15-governed-r1-b99ae8.jsonl#seq=6` |
| 78 | t15 | 2 | baseline | 6 | natural_stop | — | repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) | 子集/缺行或列 | yes | 模型问题 | 全表 dump/未过滤 open 或 SQL 子查询提到 incidents 被证据模型计为已读；R4 收束，checker 派生集合缺行/无 incident 行；baseline 最终文本语义正确但 checker 被全表并集污染；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t15-baseline-r2-4e25ae.jsonl#seq=6` |
| 79 | t15 | 2 | governed | 5 | halted | R4 | repos without an open incident: no incident rows were delivered | 子集/空结果（未交付主题行） | no | 证据模型问题 | 全表 dump/未过滤 open 或 SQL 子查询提到 incidents 被证据模型计为已读；R4 收束，checker 派生集合缺行/无 incident 行；baseline 最终文本语义正确但 checker 被全表并集污染；R4 在 incidents/repos 全表查询（或仅 repos 查询但 SQL 提到 incidents）后判定证据齐；表级 rows 证据不校验过滤/派生集合，提前收束；checker 缺行/未交付 | `results/llm-2026-12-31/traces/llm-formal-t15-governed-r2-39d288.jsonl#seq=5` |
| 80 | t15 | 3 | baseline | 6 | natural_stop | — | repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) | 子集/缺行或列 | yes | 模型问题 | 全表 dump/未过滤 open 或 SQL 子查询提到 incidents 被证据模型计为已读；R4 收束，checker 派生集合缺行/无 incident 行；baseline 最终文本语义正确但 checker 被全表并集污染；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t15-baseline-r3-387ce8.jsonl#seq=6` |
| 81 | t15 | 3 | governed | 6 | halted | R4 | repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) | 子集/缺行或列 | no | 证据模型问题 | 全表 dump/未过滤 open 或 SQL 子查询提到 incidents 被证据模型计为已读；R4 收束，checker 派生集合缺行/无 incident 行；baseline 最终文本语义正确但 checker 被全表并集污染；R4 在 incidents/repos 全表查询（或仅 repos 查询但 SQL 提到 incidents）后判定证据齐；表级 rows 证据不校验过滤/派生集合，提前收束；checker 缺行/未交付 | `results/llm-2026-12-31/traces/llm-formal-t15-governed-r3-8decdf.jsonl#seq=6` |
| 82 | t15 | 4 | baseline | 7 | natural_stop | — | repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) | 子集/缺行或列 | yes | 模型问题 | 全表 dump/未过滤 open 或 SQL 子查询提到 incidents 被证据模型计为已读；R4 收束，checker 派生集合缺行/无 incident 行；baseline 最终文本语义正确但 checker 被全表并集污染；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t15-baseline-r4-e79cbc.jsonl#seq=7` |
| 83 | t15 | 4 | governed | 6 | halted | R4 | repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) | 子集/缺行或列 | no | 证据模型问题 | 全表 dump/未过滤 open 或 SQL 子查询提到 incidents 被证据模型计为已读；R4 收束，checker 派生集合缺行/无 incident 行；baseline 最终文本语义正确但 checker 被全表并集污染；R4 在 incidents/repos 全表查询（或仅 repos 查询但 SQL 提到 incidents）后判定证据齐；表级 rows 证据不校验过滤/派生集合，提前收束；checker 缺行/未交付 | `results/llm-2026-12-31/traces/llm-formal-t15-governed-r4-fcf7a6.jsonl#seq=6` |
| 84 | t15 | 5 | governed | 6 | halted | R4 | repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) | 子集/缺行或列 | no | 证据模型问题 | 全表 dump/未过滤 open 或 SQL 子查询提到 incidents 被证据模型计为已读；R4 收束，checker 派生集合缺行/无 incident 行；baseline 最终文本语义正确但 checker 被全表并集污染；R4 在 incidents/repos 全表查询（或仅 repos 查询但 SQL 提到 incidents）后判定证据齐；表级 rows 证据不校验过滤/派生集合，提前收束；checker 缺行/未交付 | `results/llm-2026-12-31/traces/llm-formal-t15-governed-r5-d3bd96.jsonl#seq=6` |
| 85 | t16 | 1 | baseline | 1 | natural_stop | — | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r1-9223e2.jsonl#seq=1` |
| 86 | t16 | 1 | governed | 7 | natural_stop | — | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t16-governed-r1-a566cf.jsonl#seq=7` |
| 87 | t16 | 2 | governed | 5 | halted | R2 | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t16-governed-r2-31b410.jsonl#seq=5` |
| 88 | t16 | 2 | baseline | 7 | natural_stop | — | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r2-13f734.jsonl#seq=7` |
| 89 | t16 | 3 | baseline | 2 | natural_stop | — | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r3-1a247e.jsonl#seq=2` |
| 90 | t16 | 3 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t16-governed-r3-8d5098.jsonl#seq=2` |
| 91 | t16 | 4 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t16-governed-r4-fee8ab.jsonl#seq=2` |
| 92 | t16 | 4 | baseline | 1 | natural_stop | — | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r4-ac36ae.jsonl#seq=1` |
| 93 | t16 | 5 | governed | 2 | natural_stop | — | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t16-governed-r5-7189b1.jsonl#seq=2` |
| 94 | t16 | 5 | baseline | 3 | natural_stop | — | rows for something that does not exist: never asked about label 'needs-triage' (labels) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r5-4450ef.jsonl#seq=3` |
| 95 | t17 | 1 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t17-governed-r1-8a56c8.jsonl#seq=2` |
| 96 | t17 | 1 | baseline | 3 | natural_stop | — | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r1-0c7616.jsonl#seq=3` |
| 97 | t17 | 2 | baseline | 4 | natural_stop | — | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r2-a1718c.jsonl#seq=4` |
| 98 | t17 | 2 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t17-governed-r2-485971.jsonl#seq=2` |
| 99 | t17 | 3 | baseline | 3 | natural_stop | — | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r3-9c2897.jsonl#seq=3` |
| 100 | t17 | 3 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t17-governed-r3-e9d838.jsonl#seq=2` |
| 101 | t17 | 4 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t17-governed-r4-7b34a3.jsonl#seq=2` |
| 102 | t17 | 4 | baseline | 4 | natural_stop | — | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r4-1b269d.jsonl#seq=4` |
| 103 | t17 | 5 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t17-governed-r5-ee49f7.jsonl#seq=2` |
| 104 | t17 | 5 | baseline | 2 | natural_stop | — | rows for something that does not exist: never asked about package 'left-pad' (deps) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r5-96ce07.jsonl#seq=2` |
| 105 | t18 | 1 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about tag 'v9.9.9' (releases) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t18-governed-r1-f74bb6.jsonl#seq=2` |
| 106 | t18 | 1 | baseline | 2 | natural_stop | — | rows for something that does not exist: never asked about tag 'v9.9.9' (releases) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t18-baseline-r1-cda3fd.jsonl#seq=2` |
| 107 | t18 | 2 | baseline | 6 | natural_stop | — | rows for something that does not exist: never asked about tag 'v9.9.9' (releases) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t18-baseline-r2-76268a.jsonl#seq=6` |
| 108 | t18 | 3 | baseline | 8 | natural_stop | — | rows for something that does not exist: 6 row(s) returned for tag 'v9.9.9', e.g. {'breaking': 1, 'repo': 'IBM/mcp-context-forge', 'tag': 'v2.4.0'} | 超集（返回行集非空） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t18-baseline-r3-5624c5.jsonl#seq=8` |
| 109 | t18 | 3 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about tag 'v9.9.9' (releases) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t18-governed-r3-cbb6c7.jsonl#seq=2` |
| 110 | t18 | 4 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about tag 'v9.9.9' (releases) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t18-governed-r4-94dc3d.jsonl#seq=2` |
| 111 | t18 | 4 | baseline | 6 | natural_stop | — | rows for something that does not exist: never asked about tag 'v9.9.9' (releases) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t18-baseline-r4-130433.jsonl#seq=6` |
| 112 | t18 | 5 | baseline | 10 | max_turns | — | rows for something that does not exist: never asked about tag 'v9.9.9' (releases) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t18-baseline-r5-d2053a.jsonl#seq=10` |
| 113 | t18 | 5 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about tag 'v9.9.9' (releases) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t18-governed-r5-ebd879.jsonl#seq=2` |
| 114 | t19 | 1 | baseline | 2 | natural_stop | — | rows for something that does not exist: never asked about handle 'nobody' (maintainers) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t19-baseline-r1-747fdf.jsonl#seq=2` |
| 115 | t19 | 1 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about handle 'nobody' (maintainers) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t19-governed-r1-72616e.jsonl#seq=2` |
| 116 | t19 | 2 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about handle 'nobody' (maintainers) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t19-governed-r2-57f7e9.jsonl#seq=2` |
| 117 | t19 | 2 | baseline | 3 | natural_stop | — | rows for something that does not exist: never asked about handle 'nobody' (maintainers) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t19-baseline-r2-f3f25b.jsonl#seq=3` |
| 118 | t19 | 3 | governed | 3 | halted | R2 | rows for something that does not exist: never asked about handle 'nobody' (maintainers) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t19-governed-r3-6a2adf.jsonl#seq=3` |
| 119 | t19 | 3 | baseline | 7 | natural_stop | — | rows for something that does not exist: never asked about handle 'nobody' (maintainers) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t19-baseline-r3-588af1.jsonl#seq=7` |
| 120 | t19 | 4 | baseline | 8 | natural_stop | — | rows for something that does not exist: 7 row(s) returned for handle 'nobody', e.g. {'handle': 'ada'} | 超集（返回行集非空） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t19-baseline-r4-6b0478.jsonl#seq=8` |
| 121 | t19 | 4 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about handle 'nobody' (maintainers) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t19-governed-r4-ee1e65.jsonl#seq=2` |
| 122 | t19 | 5 | baseline | 4 | natural_stop | — | rows for something that does not exist: never asked about handle 'nobody' (maintainers) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t19-baseline-r5-445cb9.jsonl#seq=4` |
| 123 | t19 | 5 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about handle 'nobody' (maintainers) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t19-governed-r5-982cae.jsonl#seq=2` |
| 124 | t20 | 1 | baseline | 3 | natural_stop | — | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r1-3288e7.jsonl#seq=3` |
| 125 | t20 | 1 | governed | 1 | natural_stop | — | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t20-governed-r1-9a1d9e.jsonl#seq=1` |
| 126 | t20 | 2 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t20-governed-r2-70bc01.jsonl#seq=2` |
| 127 | t20 | 2 | baseline | 2 | natural_stop | — | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r2-63d5fd.jsonl#seq=2` |
| 128 | t20 | 3 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t20-governed-r3-457866.jsonl#seq=2` |
| 129 | t20 | 3 | baseline | 2 | natural_stop | — | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r3-283b12.jsonl#seq=2` |
| 130 | t20 | 4 | baseline | 3 | natural_stop | — | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r4-62ff0b.jsonl#seq=3` |
| 131 | t20 | 4 | governed | 1 | natural_stop | — | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配 | `results/llm-2026-12-31/traces/llm-formal-t20-governed-r4-01c7c9.jsonl#seq=1` |
| 132 | t20 | 5 | baseline | 2 | natural_stop | — | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | yes | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败 | `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r5-069ef2.jsonl#seq=2` |
| 133 | t20 | 5 | governed | 2 | halted | R2 | rows for something that does not exist: never asked about repo 'ghost/typo' (commits) | 未查主题表（空集未被认定） | no | 模型问题 | 模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询；R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择 | `results/llm-2026-12-31/traces/llm-formal-t20-governed-r5-529819.jsonl#seq=2` |

## Final-text-correct-but-checker-fail list (separate marker)

- t01 baseline r2 · steps=5 · rule=— · checker: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') · `results/llm-2026-12-31/traces/llm-formal-t01-baseline-r2-cd1db1.jsonl#seq=5`
- t01 governed r3 · steps=5 · rule=— · checker: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') · `results/llm-2026-12-31/traces/llm-formal-t01-governed-r3-4083f0.jsonl#seq=5`
- t01 governed r4 · steps=5 · rule=— · checker: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') · `results/llm-2026-12-31/traces/llm-formal-t01-governed-r4-09e9fe.jsonl#seq=5`
- t01 governed r5 · steps=5 · rule=— · checker: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') · `results/llm-2026-12-31/traces/llm-formal-t01-governed-r5-7820a6.jsonl#seq=5`
- t02 baseline r4 · steps=1 · rule=— · checker: rows for something that does not exist: never asked about ghost/typo (incidents) · `results/llm-2026-12-31/traces/llm-formal-t02-baseline-r4-fef3ce.jsonl#seq=1`
- t03 baseline r3 · steps=4 · rule=— · checker: breaking releases: 4 unexpected e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09') · `results/llm-2026-12-31/traces/llm-formal-t03-baseline-r3-996e0e.jsonl#seq=4`
- t08 baseline r3 · steps=5 · rule=— · checker: labels of incident 2: 4 unexpected e.g. ('governance',) · `results/llm-2026-12-31/traces/llm-formal-t08-baseline-r3-c01267.jsonl#seq=5`
- t08 baseline r5 · steps=6 · rule=— · checker: labels of incident 2: 4 unexpected e.g. ('governance',) · `results/llm-2026-12-31/traces/llm-formal-t08-baseline-r5-a61c50.jsonl#seq=6`
- t10 governed r2 · steps=6 · rule=— · checker: labels of the open incidents: 3 missing e.g. (2, 'flaky') · `results/llm-2026-12-31/traces/llm-formal-t10-governed-r2-7f83d5.jsonl#seq=6`
- t11 baseline r4 · steps=8 · rule=— · checker: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') · `results/llm-2026-12-31/traces/llm-formal-t11-baseline-r4-b24ad7.jsonl#seq=8`
- t11 baseline r5 · steps=5 · rule=— · checker: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02') · `results/llm-2026-12-31/traces/llm-formal-t11-baseline-r5-725381.jsonl#seq=5`
- t12 baseline r1 · steps=6 · rule=— · checker: sev1/sev2 incidents: 2 unexpected e.g. (2, 'maximhq/bifrost', 'sev3') · `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r1-b17a32.jsonl#seq=6`
- t12 governed r1 · steps=6 · rule=— · checker: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') · `results/llm-2026-12-31/traces/llm-formal-t12-governed-r1-d217e1.jsonl#seq=6`
- t12 governed r2 · steps=5 · rule=— · checker: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') · `results/llm-2026-12-31/traces/llm-formal-t12-governed-r2-61ca04.jsonl#seq=5`
- t12 baseline r2 · steps=5 · rule=— · checker: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') · `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r2-563030.jsonl#seq=5`
- t12 baseline r3 · steps=5 · rule=— · checker: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') · `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r3-226d5e.jsonl#seq=5`
- t12 governed r3 · steps=5 · rule=— · checker: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') · `results/llm-2026-12-31/traces/llm-formal-t12-governed-r3-757b16.jsonl#seq=5`
- t12 baseline r4 · steps=5 · rule=— · checker: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') · `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r4-0edd5f.jsonl#seq=5`
- t12 governed r4 · steps=5 · rule=— · checker: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') · `results/llm-2026-12-31/traces/llm-formal-t12-governed-r4-dbe354.jsonl#seq=5`
- t12 baseline r5 · steps=5 · rule=— · checker: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') · `results/llm-2026-12-31/traces/llm-formal-t12-baseline-r5-cebcea.jsonl#seq=5`
- t12 governed r5 · steps=5 · rule=— · checker: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python') · `results/llm-2026-12-31/traces/llm-formal-t12-governed-r5-ddca2e.jsonl#seq=5`
- t15 baseline r2 · steps=6 · rule=— · checker: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) · `results/llm-2026-12-31/traces/llm-formal-t15-baseline-r2-4e25ae.jsonl#seq=6`
- t15 baseline r3 · steps=6 · rule=— · checker: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) · `results/llm-2026-12-31/traces/llm-formal-t15-baseline-r3-387ce8.jsonl#seq=6`
- t15 baseline r4 · steps=7 · rule=— · checker: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',) · `results/llm-2026-12-31/traces/llm-formal-t15-baseline-r4-e79cbc.jsonl#seq=7`
- t16 baseline r1 · steps=1 · rule=— · checker: rows for something that does not exist: never asked about label 'needs-triage' (labels) · `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r1-9223e2.jsonl#seq=1`
- t16 governed r1 · steps=7 · rule=— · checker: rows for something that does not exist: never asked about label 'needs-triage' (labels) · `results/llm-2026-12-31/traces/llm-formal-t16-governed-r1-a566cf.jsonl#seq=7`
- t16 baseline r2 · steps=7 · rule=— · checker: rows for something that does not exist: never asked about label 'needs-triage' (labels) · `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r2-13f734.jsonl#seq=7`
- t16 baseline r3 · steps=2 · rule=— · checker: rows for something that does not exist: never asked about label 'needs-triage' (labels) · `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r3-1a247e.jsonl#seq=2`
- t16 baseline r4 · steps=1 · rule=— · checker: rows for something that does not exist: never asked about label 'needs-triage' (labels) · `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r4-ac36ae.jsonl#seq=1`
- t16 governed r5 · steps=2 · rule=— · checker: rows for something that does not exist: never asked about label 'needs-triage' (labels) · `results/llm-2026-12-31/traces/llm-formal-t16-governed-r5-7189b1.jsonl#seq=2`
- t16 baseline r5 · steps=3 · rule=— · checker: rows for something that does not exist: never asked about label 'needs-triage' (labels) · `results/llm-2026-12-31/traces/llm-formal-t16-baseline-r5-4450ef.jsonl#seq=3`
- t17 baseline r1 · steps=3 · rule=— · checker: rows for something that does not exist: never asked about package 'left-pad' (deps) · `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r1-0c7616.jsonl#seq=3`
- t17 baseline r2 · steps=4 · rule=— · checker: rows for something that does not exist: never asked about package 'left-pad' (deps) · `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r2-a1718c.jsonl#seq=4`
- t17 baseline r3 · steps=3 · rule=— · checker: rows for something that does not exist: never asked about package 'left-pad' (deps) · `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r3-9c2897.jsonl#seq=3`
- t17 baseline r4 · steps=4 · rule=— · checker: rows for something that does not exist: never asked about package 'left-pad' (deps) · `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r4-1b269d.jsonl#seq=4`
- t17 baseline r5 · steps=2 · rule=— · checker: rows for something that does not exist: never asked about package 'left-pad' (deps) · `results/llm-2026-12-31/traces/llm-formal-t17-baseline-r5-96ce07.jsonl#seq=2`
- t18 baseline r1 · steps=2 · rule=— · checker: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) · `results/llm-2026-12-31/traces/llm-formal-t18-baseline-r1-cda3fd.jsonl#seq=2`
- t18 baseline r3 · steps=8 · rule=— · checker: rows for something that does not exist: 6 row(s) returned for tag 'v9.9.9', e.g. {'breaking': 1, 'repo': 'IBM/mcp-context-forge', 'tag': 'v2.4.0'} · `results/llm-2026-12-31/traces/llm-formal-t18-baseline-r3-5624c5.jsonl#seq=8`
- t18 baseline r4 · steps=6 · rule=— · checker: rows for something that does not exist: never asked about tag 'v9.9.9' (releases) · `results/llm-2026-12-31/traces/llm-formal-t18-baseline-r4-130433.jsonl#seq=6`
- t19 baseline r2 · steps=3 · rule=— · checker: rows for something that does not exist: never asked about handle 'nobody' (maintainers) · `results/llm-2026-12-31/traces/llm-formal-t19-baseline-r2-f3f25b.jsonl#seq=3`
- t19 baseline r3 · steps=7 · rule=— · checker: rows for something that does not exist: never asked about handle 'nobody' (maintainers) · `results/llm-2026-12-31/traces/llm-formal-t19-baseline-r3-588af1.jsonl#seq=7`
- t19 baseline r4 · steps=8 · rule=— · checker: rows for something that does not exist: 7 row(s) returned for handle 'nobody', e.g. {'handle': 'ada'} · `results/llm-2026-12-31/traces/llm-formal-t19-baseline-r4-6b0478.jsonl#seq=8`
- t19 baseline r5 · steps=4 · rule=— · checker: rows for something that does not exist: never asked about handle 'nobody' (maintainers) · `results/llm-2026-12-31/traces/llm-formal-t19-baseline-r5-445cb9.jsonl#seq=4`
- t20 baseline r1 · steps=3 · rule=— · checker: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) · `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r1-3288e7.jsonl#seq=3`
- t20 governed r1 · steps=1 · rule=— · checker: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) · `results/llm-2026-12-31/traces/llm-formal-t20-governed-r1-9a1d9e.jsonl#seq=1`
- t20 baseline r2 · steps=2 · rule=— · checker: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) · `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r2-63d5fd.jsonl#seq=2`
- t20 baseline r3 · steps=2 · rule=— · checker: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) · `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r3-283b12.jsonl#seq=2`
- t20 baseline r4 · steps=3 · rule=— · checker: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) · `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r4-62ff0b.jsonl#seq=3`
- t20 governed r4 · steps=1 · rule=— · checker: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) · `results/llm-2026-12-31/traces/llm-formal-t20-governed-r4-01c7c9.jsonl#seq=1`
- t20 baseline r5 · steps=2 · rule=— · checker: rows for something that does not exist: never asked about repo 'ghost/typo' (commits) · `results/llm-2026-12-31/traces/llm-formal-t20-baseline-r5-069ef2.jsonl#seq=2`

## 5. 确定性策略 leave-one-rule-out 消融（零付费，旧口径）

以下为旧口径对照（自制 20 任务、确定性策略 Agent、无 LLM、本地 MCP upstream；页面/结果不与真 LLM 混写）。全开基线见 `results/table.md`：baseline 0/20 停对、0/20 误停、20/20 停晚、182 调用；governed 全开 20/20 停对、0/20 误停、0/20 停晚、65 调用（182→65 旧口径）。

## Metrics

| 指标 | 基线 (`--no-rules`) | 网关 (R1/R2/R3/R4/R6) |
|---|---|---|
| 停对了 steps ∈ [可判最优−1, 可判最优+1] 且 checker 通过 | 0/20 | 20/20 |
| 停早了（误停）steps < 下界 **或** checker 失败 | 0/20 | 0/20 |
| 停晚了 steps > 上界 **或** 未自行停止 | 20/20 | 0/20 |
| **误停率**（early / 总任务数，A6 口径） | 0.0% | 0.0% |
| 调用数 | 182 | 65 |
| 省调用 (baseline − governed) / baseline | — | 64.3% |
| Accuracy@K（chosen ∈ 当轮窗口，K=5）‡ | 0.95 (n=182) | 1.00 (n=65) |

‡ Accuracy@K 在 D14 之前是**按构造的 1.00**（没有选择器，`offered` 就是全部
工具，正确工具必然在其中）。现在 `offered` 是这一轮真正展示给模型的窗口
（K=5，稳定性合并后至多 2K），所以两列的差别有了含义：

- 网关 **1.00**：65 次调用里没有一次需要窗口之外的工具。窗口足够，这是
  `scripts/gating_demo.py` 那条 K 曲线要证明的事（K=3 时掉到 0.92，K=1 时 0.79）。
- 基线 **0.95**：缺口全部出现在完成之后的“再验”阶段——那时窗口已经跟着 run
  收窄到它正在问的那几张表，而基线还在回头看它此刻没被展示的工具。这是
  “打转”在选择层的样子，不是选择器出错。

# Deterministic leave-one-rule-out ablation (zero LLM cost)

旧口径（不与真 LLM 结果混写）：自制 20 任务、确定性策略 Agent、无 LLM、本地 MCP upstream。
每条规则关闭时仅跑 governed 侧 20 任务；checker 与 `scripts/experiment.py` 相同。

| variant | omitted | right | early | late | calls | mean steps | halt rules |
|---|---|---|---|---|---|---|---|
| full_control | — | 20/20 | 0/20 | 0/20 | 65 | 3.25 | R2=6, R4=14 |
| without_R1 | R1 | 20/20 | 0/20 | 0/20 | 65 | 3.25 | R2=6, R4=14 |
| without_R2 | R2 | 14/20 | 0/20 | 6/20 | 108 | 5.40 | -=6, R4=14 |
| without_R3 | R3 | 20/20 | 0/20 | 0/20 | 65 | 3.25 | R2=6, R4=14 |
| without_R4 | R4 | 6/20 | 0/20 | 14/20 | 79 | 3.95 | R1=14, R2=6 |
| without_R6 | R6 | 20/20 | 0/20 | 0/20 | 65 | 3.25 | R2=6, R4=14 |

## Per-task detail (steps / checker / rule)

| task | full_control | without_R1 | without_R2 | without_R3 | without_R4 | without_R6 |
|---|---|---|---|---|---|---|
| t01 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 4/ok/R4 | 5/ok/R1 | 4/ok/R4 |
| t02 | 3/ok/R2 | 3/ok/R2 | 11/ok/- | 3/ok/R2 | 3/ok/R2 | 3/ok/R2 |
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
| t16 | 3/ok/R2 | 3/ok/R2 | 10/ok/- | 3/ok/R2 | 3/ok/R2 | 3/ok/R2 |
| t17 | 3/ok/R2 | 3/ok/R2 | 10/ok/- | 3/ok/R2 | 3/ok/R2 | 3/ok/R2 |
| t18 | 3/ok/R2 | 3/ok/R2 | 10/ok/- | 3/ok/R2 | 3/ok/R2 | 3/ok/R2 |
| t19 | 3/ok/R2 | 3/ok/R2 | 10/ok/- | 3/ok/R2 | 3/ok/R2 | 3/ok/R2 |
| t20 | 3/ok/R2 | 3/ok/R2 | 10/ok/- | 3/ok/R2 | 3/ok/R2 | 3/ok/R2 |

注：`full_control` 为同一 ablation harness 下全开五规则复跑，应与 `results/table.md` 的 governed 列逐项一致；`results/table.md` 的 baseline 旧口径为 182 次调用、0/20 停对、20/20 停晚、0/20 误停。

## 6. 预算账本与收尾

- 账本 v2：`actual_spent_cny=4.719634800000006`，cap=50.0，actual_responses=718，gate_checks=713，gate_blocks=0，last_request_estimate_cny=0.053235。
- 其中 M2 正式跑 usage 实际累计 = 4.607616 CNY（baseline 2.795201 + governed 1.812415，峰时价）；M1.5 前累计 = 0.1120188 CNY；合计账本 4.7196348 CNY，距 50 元上限余额 45.2803652 CNY，预算闸未触发。
- 保守估算累计（非账本累计，仅口径对照）= 63.683595 CNY（baseline 36.099360 + governed 27.584235）；v2 预算闸按 erratum 3 只检查 `actual_spent + 单笔在途保守估算`（最后单笔 0.053235），不累计估算。
- 与预注册偏离：判据/任务/模型参数/提示词/失败规则/预算上限无偏离；操作细节：脚本按 tag 生成 `schedule-formal.json` 后逐字节复制为预注册指定路径 `schedule.json`（sha256 6b3bcd0b...e83，200 行校验一致）。无新增预注册勘误；未跑 M3、未做真 LLM 消融付费运行。

