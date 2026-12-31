# Real-LLM experiment summary — tag `smoke` (generated)

- Generated: 2026-12-31T02:50:32+00:00
- Preregistration: `results/llm-2026-12-31/PREREGISTRATION.md`
- Arms: baseline = `--no-rules` (empty controller); governed = R1/R2/R3/R4/R6
- Model: `deepseek-v4-pro` @ `https://api.deepseek.com` | thinking=`disabled` | temperature=0.5 | tool_choice=`auto` | max_tokens=1024
- Order seed: 20261231 | repeats=1 | tasks=t01 | planned runs=2 | completed runs=2
- Abort reason: none

## Per-run raw rows

| order | task | rep | arm | steps | end_kind | checker | verdict | model_req | tokens hit/miss/out | latency med ms | actual CNY | est CNY | halt rule | failure |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | t01 | 1 | baseline | 4 | natural_stop | FAIL | early | 3 | 256/5583/309 | 2130.7 | 0.058667 | 0.283149 | — | checker_fail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') |
| 2 | t01 | 1 | governed | 4 | halted | FAIL | early | 2 | 3456/878/177 | 1991.7 | 0.013718 | 0.208944 | R6 | checker_fail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2') |

## Per-arm aggregates (median ± IQR; ratios are num/den with planned denominator)

| metric | baseline | governed |
|---|---|---|
| completed / planned | 1/1 | 1/1 |
| checker success rate | 0/1 (0.0%) | 0/1 (0.0%) |
| natural stop proportion | 1/1 (100.0%) | 0/1 (0.0%) |
| misstop / early rate | 1/1 (100.0%) | 1/1 (100.0%) |
| stopped late rate | 0/1 (0.0%) | 0/1 (0.0%) |
| stopped right rate | 0/1 (0.0%) | 0/1 (0.0%) |
| steps (tool calls) median (IQR) | 4.00 (IQR 0.00; n=1) | 4.00 (IQR 0.00; n=1) |
| token sums | prompt 5839 (hit 256 / miss 5583), out 309, total 6148, req 3 | prompt 4334 (hit 3456 / miss 878), out 177, total 4511, req 2 |
| actual usage cost CNY | 0.058667 | 0.013718 |
| conservative estimated cost CNY | 0.283149 | 0.208944 |
| request latency ms median (IQR) | 2130.7 (IQR 208.3; n=3) | 1991.7 (IQR 394.7; n=2) |
| failure categories | {"checker_fail": 1} | {"checker_fail": 1} |
| halt rules | {"none": 1} | {"R6": 1} |

## Paired task-level call difference

- median of per-task `median(governed) − median(baseline)` = **0.00** (IQR 0.00, n=1 tasks)
  - t01: baseline median 4 → governed median 4 (diff 0)

## Budget ledger snapshot

| view | spent CNY | cap CNY |
|---|---|---|
| conservative pre-call estimate | 0.776205 | 50.000000 |
| actual usage (peak prices) | 0.072385 | 50.000000 |

Prices: DeepSeek official CNY list price for `deepseek-v4-pro` peak hours (input cache hit 0.30 / cache miss 9.0 / output 27.0 CNY per 1M tokens), queried 2026-12-31 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ .
Latency is client wall clock per model request including network and retry backoff.
