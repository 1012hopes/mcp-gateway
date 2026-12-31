> **SYNTHETIC FAKE LLM — OFFLINE SELF-TEST ONLY, NOT EXPERIMENT DATA**

# Real-LLM experiment summary — tag `m15-budget-gate-demo` (generated)

- Generated: 2026-12-31T03:16:04+00:00
- Preregistration: `results/llm-2026-12-31/PREREGISTRATION.md`
- Arms: baseline = `--no-rules` (empty controller); governed = R1/R2/R3/R4/R6
- Model: `deepseek-v4-pro` @ `https://api.deepseek.com` | thinking=`disabled` | temperature=0.5 | tool_choice=`auto` | max_tokens=1024
- Order seed: 20261231 | repeats=1 | tasks=t01 | planned runs=1 | completed runs=1
- Abort reason: budget_exceeded

## Per-run raw rows

| order | task | rep | arm | steps | end_kind | checker | verdict | model_req | tokens hit/miss/out | latency med ms | actual CNY | est CNY | halt rule | failure |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | t01 | 1 | baseline | 0 | budget_exceeded | FAIL | early | 0 | 0/0/0 | 0.0 | 0.000000 | 0.000000 | — | budget_exceeded: budget gate would exceed cap: actual 0.00000000 + request estimate 0.14466600 > 0.00000100 CNY; requ |

## Per-arm aggregates (median ± IQR; ratios are num/den with planned denominator)

| metric | baseline | governed |
|---|---|---|
| completed / planned | 1/1 | — |
| checker success rate | 0/1 (0.0%) | — |
| natural stop proportion | 0/1 (0.0%) | — |
| misstop / early rate | 1/1 (100.0%) | — |
| stopped late rate | 0/1 (0.0%) | — |
| stopped right rate | 0/1 (0.0%) | — |
| steps (tool calls) median (IQR) | 0.00 (IQR 0.00; n=1) | — |
| token sums | prompt 0 (hit 0 / miss 0), out 0, total 0, req 0 | — |
| actual usage cost CNY | 0.000000 | — |
| conservative estimated cost CNY | 0.000000 | — |
| request latency ms median (IQR) | — (IQR —; n=0) | — |
| failure categories | {"budget_exceeded": 1} | — |
| halt rules | {"none": 1} | — |
| halt states | {"none": 1} | — |

## Paired task-level call difference

- not computed (both arms need at least one run on the same task)

## Budget ledger snapshot (schema v2: actual cumulative + per-request estimate gate)

| view | CNY | cap CNY |
|---|---|---|
| actual usage cumulative (peak prices) | 0.0000000000 | 0.000001 |
| last request conservative estimate (not accumulated) | 0.144666 | 0.000001 |
| gate checks / pre-call blocks | 1 / 1 | — |

Gate rule: block before sending when `actual_spent_cny + current request estimate > cap`; estimates are never accumulated, only usage-based actual cost is added after a response.
Prices: DeepSeek official CNY list price for `deepseek-v4-pro` peak hours (input cache hit 0.30 / cache miss 9.0 / output 27.0 CNY per 1M tokens), queried 2026-12-31 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ .
Latency is client wall clock per model request including network and retry backoff.
