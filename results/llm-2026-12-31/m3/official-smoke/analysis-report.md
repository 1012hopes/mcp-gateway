# M3 smoke analysis (official-smoke)

- runs: 5/5; chats/calls: 9
- integrity: schedule=True, unique=5, traces=5, chain=True, param_bad=0, false_r6=0

## Arm summary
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
      },
      "run_latency_ms": {
        "n": 5,
        "median": 6131.0,
        "q1": 4860.0,
        "q3": 6224.0,
        "iqr": 1364.0
      },
      "calls_actual_cost_cny": 0.082914,
      "request_tokens": {
        "prompt_tokens": 19633,
        "completion_tokens": 651,
        "total_tokens": 20284,
        "prompt_cache_hit_tokens": 12800,
        "prompt_cache_miss_tokens": 6833
      },
      "parse_failure": 0,
      "zero_step_runs": 0
    }
  },
  "paired": {},
  "paired_by_task": {},
  "paired_diff_median": {
    "n": 0,
    "median": null,
    "q1": null,
    "q3": null,
    "iqr": null
  }
}
```

## Rule hits (governed)
| rule | hits/den | checker ok/fail | early/late/right | tasks |
|---|---:|---:|---:|---|
| R1 | 0/5 | 0/0 | 0/0/0 | — |
| R2 | 0/5 | 0/0 | 0/0/0 | — |
| R3 | 0/5 | 0/0 | 0/0/0 | — |
| R4 | 5/5 | 5/0 | 0/1/4 | s01, s02, s03, s04, s05 |
| R6 | 0/5 | 0/0 | 0/0/0 | — |
| none | 0/5 | 0/0 | 0/0/0 | — |


## Mis-stop attribution
Total early: 0; by_arm={'governed': {}}