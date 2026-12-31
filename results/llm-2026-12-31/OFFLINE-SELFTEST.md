# M1 offline self-test evidence (no network, no money)

- Date: 2026-12-31 (Asia/Shanghai)
- Python: 3.12.1 (`E:\mcp-gateway\.venv\Scripts\python.exe`), mcp 2.3.0, httpx2 2.16.0, Windows
- Preregistration: `results/llm-2026-12-31/PREREGISTRATION.md`

## 1. LLM policy / experiment helper unit tests (MockTransport)

Command:

```
.venv\Scripts\python.exe -m unittest tests.test_llm_policy -v
```

Result (log: `offline/unittest-llm-policy.log`):

```
Ran 34 tests in 0.095s
OK
```

Covers: function-tool conversion with provider-safe name encoding + decode,
payload/parameters (model, thinking disabled, temperature 0.5, max_tokens 1024,
tool_choice auto, no extra sampling params), single/multiple tool_call queue
(one model request while draining, tool_call_id pairing), pure-text natural
stop, invalid JSON / non-object / unknown tool / duplicate id / missing
message / missing type parse_failure (no retry, batch rejected atomically),
finish_reason=length truncated, model mismatch, retries 500/429/transport
timeout with 2s then 4s backoff, non-retryable 400, retry exhaustion api_error,
usage/price/estimate formulas, API key precedence (env -> .env -> API_KEY
fallback, fake values only), budget ledger cumulative persistence + cap shrink,
policy stops before send when pre-call estimate exceeds cap, policy stops after
response when actual usage exceeds cap, schedule determinism/interleaving,
verdict/failure category rules, median/IQR linear interpolation, CLI safety
guards (40 runs / 4 runs refused without --formal; --formal truncated refused;
2-run dry-run writes schedule only, no ledger), fake LLM script sequence.

## 2. Offline end-to-end pipeline with fake LLM (real gateway, MockTransport)

Command:

```
.venv\Scripts\python.exe scripts\experiment_llm.py --fake-llm --only t01 --repeats 1 --tag offline-selftest --out results\llm-2026-12-31\offline --ledger results\llm-2026-12-31\offline\offline-selftest-ledger.json --budget-cap-cny 50
```

Result (`offline/pipeline-selftest.log`, `script_exit=0`):

- baseline: steps=4, end=natural_stop, checker=ok, verdict=right, tokens=3200
- governed: steps=3, end=halted (gateway HALTED_COMPLETE, R4), checker=ok, verdict=right, tokens=1920
- ledger offline synthetic: conservative=0.642726 CNY, actual=0.037920 CNY (fake usage)

Note: this is synthetic fake-response data, not experiment results.

## 3. Budget gate tiny-cap demonstration

Command:

```
.venv\Scripts\python.exe scripts\experiment_llm.py --fake-llm --only t01 --repeats 1 --arms baseline --tag budget-gate-demo --out results\llm-2026-12-31\offline --budget-cap-cny 0.000001 --ledger results\llm-2026-12-31\offline\offline-gate-demo-ledger.json
```

Result (`offline/budget-gate-demo.log`, `script_exit=3`):

- stopped BEFORE sending any request: steps=0, end=budget_exceeded, tokens=0,
  actual_cny=0.000000, conservative ledger remaining 0.000000 (cap 0.000001)
- run recorded `budget_exceeded` / failure classification; no API request made
- uses separate offline ledger; official `BUDGET_LEDGER.json` untouched by demo

## 4. Full unittest suite (M1 regression)

Command:

```
.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```

Result (`results/llm-2026-12-31/unittest-full.log`, exit 0):

```
Ran 668 tests in 188.821s
OK (skipped=1)
```

(M0 baseline was 634 tests: 633 passed / 1 skipped on Windows; +34 new
`tests/test_llm_policy.py` tests = 668; the single skip is the pre-existing
Windows symlink skip.)

## 5. Deterministic experiment smoke (CI-equivalent)

Command:

```
.venv\Scripts\python.exe scripts\experiment.py --only t01,t02 --out results\llm-2026-12-31\offline\experiment-smoke.md
```

Result (`offline/experiment-smoke.log`, exit 0):

```
misstop 0/2 (0.0%) | right 2/2 | late 0/2 | calls 20 -> 7 (65.0% saved)
PASS: 2/2 stopped correctly, 0 misstops, 65.0% of the calls saved
```

## 6. Key hygiene check

A local Python scan searched all workspace files except `.env`, `.git`, `.venv`
for the literal value read from the gitignored `.env` key; result:
`secret_found=True leak_hits=[]` (no key value written to any file/log).
`git ls-files .env` returned nothing; `git check-ignore -v .env` shows
`.gitignore:29:.env`.
