# Real-LLM experiment summary — tag `retest` (generated)

- Generated: 2026-12-31T03:28:37+00:00
- Preregistration: `results/llm-2026-12-31/PREREGISTRATION.md`
- Arms: baseline = `--no-rules` (empty controller); governed = R1/R2/R3/R4/R6
- Model: `deepseek-v4-pro` @ `https://api.deepseek.com` | thinking=`disabled` | temperature=0.5 | tool_choice=`auto` | max_tokens=1024
- Order seed: 20261231 | repeats=1 | tasks=t01 | planned runs=1 | completed runs=1
- Abort reason: none

## Per-run raw rows

| order | task | rep | arm | steps | end_kind | checker | verdict | model_req | tokens hit/miss/out | latency med ms | actual CNY | est CNY | halt rule | failure |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | t01 | 1 | governed | 5 | natural_stop | FAIL | early | 4 | 4224/3069/398 | 2063.1 | 0.039634 | 0.358398 | — | checker_fail: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3') |

## Per-arm aggregates (median ± IQR; ratios are num/den with planned denominator)

| metric | baseline | governed |
|---|---|---|
| completed / planned | — | 1/1 |
| checker success rate | — | 0/1 (0.0%) |
| natural stop proportion | — | 1/1 (100.0%) |
| misstop / early rate | — | 1/1 (100.0%) |
| stopped late rate | — | 0/1 (0.0%) |
| stopped right rate | — | 0/1 (0.0%) |
| steps (tool calls) median (IQR) | — | 5.00 (IQR 0.00; n=1) |
| token sums | — | prompt 7293 (hit 4224 / miss 3069), out 398, total 7691, req 4 |
| actual usage cost CNY | — | 0.039634 |
| conservative estimated cost CNY | — | 0.358398 |
| request latency ms median (IQR) | — | 2063.1 (IQR 376.5; n=4) |
| failure categories | — | {"checker_fail": 1} |
| halt rules | — | {"none": 1} |
| halt states | — | {"none": 1} |

## Paired task-level call difference

- not computed (both arms need at least one run on the same task)

## Budget ledger snapshot (schema v2: actual cumulative + per-request estimate gate)

| view | CNY | cap CNY |
|---|---|---|
| actual usage cumulative (peak prices) | 0.1120188000 | 50.000000 |
| last request conservative estimate (not accumulated) | 0.079605 | 50.000000 |
| gate checks / pre-call blocks | 4 / 0 | — |

Gate rule: block before sending when `actual_spent_cny + current request estimate > cap`; estimates are never accumulated, only usage-based actual cost is added after a response.
Prices: DeepSeek official CNY list price for `deepseek-v4-pro` peak hours (input cache hit 0.30 / cache miss 9.0 / output 27.0 CNY per 1M tokens), queried 2026-12-31 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ .
Latency is client wall clock per model request including network and retry backoff.
