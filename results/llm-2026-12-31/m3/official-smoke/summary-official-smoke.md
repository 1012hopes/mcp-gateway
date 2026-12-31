# M3 smoke summary (official-smoke)

- planned: 5; completed: 5
- abort_reason: none
- ledger actual: 10.0182774000 CNY / cap 50.000000 CNY

```json
{
  "arms": {
    "governed": {
      "arm": "governed",
      "planned_runs": 5,
      "completed_runs": 5,
      "checker_pass": {
        "num": 5,
        "den": 5
      },
      "natural_stop": {
        "num": 0,
        "den": 5
      },
      "early_misstop": {
        "num": 0,
        "den": 5
      },
      "late_stop": {
        "num": 1,
        "den": 5
      },
      "right": {
        "num": 4,
        "den": 5
      },
      "failure_categories": {
        "ok": 5
      },
      "halt_rules": {
        "R4": 5
      },
      "halt_states": {
        "HALTED_COMPLETE": 5
      },
      "steps": {
        "n": 5,
        "median": 2.0,
        "q1": 1.0,
        "q3": 2.0,
        "iqr": 1.0
      },
      "steps_values": [
        2,
        2,
        1,
        1,
        3
      ],
      "request_latency_ms": {
        "n": 9,
        "median": 1699.34,
        "q1": 1656.54,
        "q3": 1871.28,
        "iqr": 214.74
      },
      "tokens": {
        "prompt_tokens": 19633,
        "completion_tokens": 651,
        "total_tokens": 20284,
        "prompt_cache_hit_tokens": 12800,
        "prompt_cache_miss_tokens": 6833,
        "model_requests": 9,
        "actual_cost_cny": 0.082914,
        "estimated_cost_cny": 0.947565
      }
    }
  },
  "paired": {}
}
```
