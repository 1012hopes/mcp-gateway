> **SYNTHETIC FAKE LLM — OFFLINE SELF-TEST ONLY, NOT EXPERIMENT DATA**

# Real-LLM experiment summary — tag `m15-offline-selftest` (generated)

- Generated: 2026-12-31T03:16:32+00:00
- Preregistration: `results/llm-2026-12-31/PREREGISTRATION.md`
- Arms: baseline = `--no-rules` (empty controller); governed = R1/R2/R3/R4/R6
- Model: `deepseek-v4-pro` @ `https://api.deepseek.com` | thinking=`disabled` | temperature=0.5 | tool_choice=`auto` | max_tokens=1024
- Order seed: 20261231 | repeats=1 | tasks=t01 | planned runs=2 | completed runs=2
- Abort reason: none

## Per-run raw rows

| order | task | rep | arm | steps | end_kind | checker | verdict | model_req | tokens hit/miss/out | latency med ms | actual CNY | est CNY | halt rule | failure |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | t01 | 1 | baseline | 4 | natural_stop | ok | right | 5 | 1000/2000/200 | 0.7 | 0.023700 | 0.388548 | — | ok |
| 2 | t01 | 1 | governed | 3 | halted | ok | right | 3 | 600/1200/120 | 0.6 | 0.014220 | 0.254178 | R4 | ok |

## Per-arm aggregates (median ± IQR; ratios are num/den with planned denominator)

| metric | baseline | governed |
|---|---|---|
| completed / planned | 1/1 | 1/1 |
| checker success rate | 1/1 (100.0%) | 1/1 (100.0%) |
| natural stop proportion | 1/1 (100.0%) | 0/1 (0.0%) |
| misstop / early rate | 0/1 (0.0%) | 0/1 (0.0%) |
| stopped late rate | 0/1 (0.0%) | 0/1 (0.0%) |
| stopped right rate | 1/1 (100.0%) | 1/1 (100.0%) |
| steps (tool calls) median (IQR) | 4.00 (IQR 0.00; n=1) | 3.00 (IQR 0.00; n=1) |
| token sums | prompt 3000 (hit 1000 / miss 2000), out 200, total 3200, req 5 | prompt 1800 (hit 600 / miss 1200), out 120, total 1920, req 3 |
| actual usage cost CNY | 0.023700 | 0.014220 |
| conservative estimated cost CNY | 0.388548 | 0.254178 |
| request latency ms median (IQR) | 0.7 (IQR 0.2; n=5) | 0.6 (IQR 0.0; n=3) |
| failure categories | {"ok": 1} | {"ok": 1} |
| halt rules | {"none": 1} | {"R4": 1} |
| halt states | {"none": 1} | {"HALTED_COMPLETE": 1} |

## Paired task-level call difference

- median of per-task `median(governed) − median(baseline)` = **-1.00** (IQR 0.00, n=1 tasks)
  - t01: baseline median 4 → governed median 3 (diff -1)

## Budget ledger snapshot (schema v2: actual cumulative + per-request estimate gate)

| view | CNY | cap CNY |
|---|---|---|
| actual usage cumulative (peak prices) | 0.0379200000 | 50.000000 |
| last request conservative estimate (not accumulated) | 0.058311 | 50.000000 |
| gate checks / pre-call blocks | 8 / 0 | — |

Gate rule: block before sending when `actual_spent_cny + current request estimate > cap`; estimates are never accumulated, only usage-based actual cost is added after a response.
Prices: DeepSeek official CNY list price for `deepseek-v4-pro` peak hours (input cache hit 0.30 / cache miss 9.0 / output 27.0 CNY per 1M tokens), queried 2026-12-31 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ .
Latency is client wall clock per model request including network and retry backoff.
