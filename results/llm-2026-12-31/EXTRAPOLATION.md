# M1 real-LLM smoke cost & M2 (200-run) extrapolation

- Execution date: 2026-12-31 (Asia/Shanghai, Thursday, peak hours)
- Model: `deepseek-v4-pro`, base_url `https://api.deepseek.com`, thinking
  disabled, temperature 0.5, tool_choice auto, max_tokens 1024, stream false
- Prices (official CNY list, peak hours, queried 2026-12-31 10:38 CST):
  `https://api-docs.deepseek.com/zh-cn/quick_start/pricing/`
  - input cache hit 0.30 CNY / 1M tokens
  - input cache miss 9.0 CNY / 1M tokens
  - output 27.0 CNY / 1M tokens
  - Official CNY prices are used directly; no FX conversion/rate involved.
- Source data: `runs-smoke.jsonl`, `calls-smoke.jsonl`, `summary-smoke.md`,
  `BUDGET_LEDGER.json` (clean sample = 2 runs after tool-name encoding fix).

## Clean smoke sample totals (t01 × baseline × 1 + governed × 1)

| arm | model req | prompt | hit | miss | output | total tokens | actual CNY | conservative est CNY |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 3 | 5839 | 256 | 5583 | 309 | 6148 | 0.0586668 | 0.283149 |
| governed | 2 | 4334 | 3456 | 878 | 177 | 4511 | 0.0137178 | 0.208944 |
| **total (2 runs)** | **5** | **10173** | **3712** | **6461** | **486** | **10659** | **0.0723846** | **0.492093** |

Per-request details (latency is client wall clock incl. network; no retries):

| arm | req | latency ms | prompt | hit | miss | out | total | finish | tool_calls | actual CNY |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| baseline | 1 | 2344.71 | 3250 | 0 | 3250 | 73 | 3323 | tool_calls | 2 | 0.031221 |
| baseline | 2 | 2130.74 | 1083 | 0 | 1083 | 103 | 1186 | tool_calls | 2 | 0.012528 |
| baseline | 3 | 1928.15 | 1506 | 256 | 1250 | 133 | 1639 | stop | 0 | 0.0149178 |
| governed | 1 | 1597.04 | 3250 | 3200 | 50 | 74 | 3324 | tool_calls | 2 | 0.003408 |
| governed | 2 | 2386.45 | 1084 | 256 | 828 | 103 | 1187 | tool_calls | 2 | 0.0103098 |

Checker: baseline FAIL, governed FAIL (both `unresolved incidents: 2
unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2')`). Governed halted
R6/DEGRADED on the 4th offered call; baseline natural stop after 4 steps.

## Extrapolation to M2 200 runs (20 tasks × 2 arms × 5 repeats)

Method from PREREGISTRATION §9: sample total tokens × 100 (200 / 2 runs).

| tier | formula | 200-run CNY | vs 50 cap |
|---|---|---:|---|
| (1) Peak conservative tier (all input priced as cache miss) | (10173×9.0 + 486×27.0)/1e6 × 100 | **10.467900** | within cap |
| (2) Actual cache-structure tier (sample hit/miss/output split) | (3712×0.30 + 6461×9.0 + 486×27.0)/1e6 × 100 | **7.238460** | within cap |
| Reference: pre-call conservative formula linear bound (clean sample) | 0.492093 × 100 | **49.209300** | within 50 alone |
| Reference: pre-call bound + already-charged ledger conservative (preflight 0.284112 + smoke 0.492093 = 0.776205) | 49.209300 + 0.776205 | **49.985505** | within 50 by only **0.014495 CNY** |

Per-sample-run ×100 sensitivity (single-run extrapolation, not the prereg
primary method, shown only to bracket arm variance):
- baseline-only: peak conservative 6.089400, actual structure 5.866680, pre-call bound 28.314900
- governed-only: peak conservative 4.378500, actual structure 1.371780, pre-call bound 20.894400

## Actual spend vs 50 cap (cumulative ledger, 2026-12-31 after M1)

- `BUDGET_LEDGER.json`: `conservative_spent_cny = 0.776205` (7 pre-deducted
  requests: 2 preflight HTTP 400 + 5 clean smoke requests); `actual_spent_cny
  = 0.0723846` (5 clean responses; preflight 400 responses had usage 0).
- Remaining conservative capacity: 50.000000 − 0.776205 = **49.223795 CNY**.
- Remaining actual capacity: 50.000000 − 0.0723846 = **49.9276154 CNY**.
- Clean smoke actual cost: **0.0723846 CNY** (0.0361923 CNY/run average).
- Preflight failed attempt actual cost: 0 CNY; conservative ledger charge
  0.284112 CNY retained (not refunded in ledger).

## Owner decision point

The preregistered peak-conservative and actual-structure tiers are far below
50 CNY (10.47 / 7.24 CNY), but the pre-call conservative formula at sample
average uses 49.985505 CNY of the 50 cap including existing ledger spend,
leaving only 0.014495 CNY. Longer M2 tasks / more turns than t01 would likely
trip the pre-call gate before all 200 runs. Owner should decide whether to
accept auto-stop risk or change budget/rule settings before M2; this M1 report
does not change any rule or budget.
