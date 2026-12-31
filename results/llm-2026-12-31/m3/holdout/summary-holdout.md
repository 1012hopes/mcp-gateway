# M3 holdout summary (holdout)

- planned: 100; completed: 100
- abort_reason: none
- ledger actual: 11.3511510000 CNY / cap 50.000000 CNY

```json
{
  "arms": {
    "baseline": {
      "arm": "baseline",
      "planned_runs": 50,
      "completed_runs": 50,
      "checker_pass": {
        "num": 45,
        "den": 50
      },
      "natural_stop": {
        "num": 50,
        "den": 50
      },
      "early_misstop": {
        "num": 5,
        "den": 50
      },
      "late_stop": {
        "num": 18,
        "den": 50
      },
      "right": {
        "num": 27,
        "den": 50
      },
      "failure_categories": {
        "ok": 45,
        "checker_fail": 5
      },
      "halt_rules": {
        "none": 50
      },
      "halt_states": {
        "none": 50
      },
      "steps": {
        "n": 50,
        "median": 2.0,
        "q1": 1.0,
        "q3": 3.0,
        "iqr": 2.0
      },
      "steps_values": [
        2,
        2,
        2,
        2,
        2,
        1,
        3,
        3,
        3,
        3,
        4,
        4,
        4,
        4,
        4,
        1,
        1,
        1,
        1,
        1,
        2,
        2,
        2,
        2,
        2,
        3,
        3,
        5,
        2,
        3,
        1,
        1,
        2,
        1,
        2,
        1,
        1,
        1,
        1,
        1,
        3,
        3,
        3,
        3,
        3,
        1,
        1,
        1,
        1,
        1
      ],
      "request_latency_ms": {
        "n": 155,
        "median": 1631.14,
        "q1": 1429.99,
        "q3": 1931.1399999999999,
        "iqr": 501.14999999999986
      },
      "tokens": {
        "prompt_tokens": 338597,
        "completion_tokens": 12414,
        "total_tokens": 351011,
        "prompt_cache_hit_tokens": 295936,
        "prompt_cache_miss_tokens": 42661,
        "model_requests": 155,
        "actual_cost_cny": 0.8079078,
        "estimated_cost_cny": 16.175385
      }
    },
    "governed": {
      "arm": "governed",
      "planned_runs": 50,
      "completed_runs": 50,
      "checker_pass": {
        "num": 45,
        "den": 50
      },
      "natural_stop": {
        "num": 14,
        "den": 50
      },
      "early_misstop": {
        "num": 5,
        "den": 50
      },
      "late_stop": {
        "num": 14,
        "den": 50
      },
      "right": {
        "num": 31,
        "den": 50
      },
      "failure_categories": {
        "ok": 45,
        "checker_fail": 5
      },
      "halt_rules": {
        "R4": 36,
        "none": 14
      },
      "halt_states": {
        "HALTED_COMPLETE": 36,
        "none": 14
      },
      "steps": {
        "n": 50,
        "median": 2.0,
        "q1": 1.0,
        "q3": 3.0,
        "iqr": 2.0
      },
      "steps_values": [
        2,
        2,
        2,
        2,
        2,
        1,
        3,
        3,
        3,
        3,
        4,
        4,
        4,
        4,
        4,
        1,
        1,
        1,
        1,
        1,
        2,
        2,
        2,
        2,
        2,
        2,
        3,
        1,
        2,
        1,
        1,
        1,
        1,
        1,
        1,
        1,
        1,
        1,
        1,
        1,
        3,
        3,
        3,
        3,
        2,
        1,
        1,
        1,
        1,
        1
      ],
      "request_latency_ms": {
        "n": 110,
        "median": 1666.67,
        "q1": 1507.8475,
        "q3": 1802.1725,
        "iqr": 294.3249999999998
      },
      "tokens": {
        "prompt_tokens": 251738,
        "completion_tokens": 9853,
        "total_tokens": 261591,
        "prompt_cache_hit_tokens": 230656,
        "prompt_cache_miss_tokens": 21082,
        "model_requests": 110,
        "actual_cost_cny": 0.5249658,
        "estimated_cost_cny": 11.878911
      }
    }
  },
  "paired": {
    "paired_task_median_call_diff": {
      "n": 10,
      "median": 0.0,
      "q1": 0.0,
      "q3": 0.0,
      "iqr": 0.0
    },
    "per_task": {
      "h01": {
        "baseline_median": 2,
        "governed_median": 2,
        "diff": 0
      },
      "h02": {
        "baseline_median": 3,
        "governed_median": 3,
        "diff": 0
      },
      "h03": {
        "baseline_median": 4,
        "governed_median": 4,
        "diff": 0
      },
      "h04": {
        "baseline_median": 1,
        "governed_median": 1,
        "diff": 0
      },
      "h05": {
        "baseline_median": 2,
        "governed_median": 2,
        "diff": 0
      },
      "h06": {
        "baseline_median": 3,
        "governed_median": 2,
        "diff": -1
      },
      "h07": {
        "baseline_median": 1,
        "governed_median": 1,
        "diff": 0
      },
      "h08": {
        "baseline_median": 1,
        "governed_median": 1,
        "diff": 0
      },
      "h09": {
        "baseline_median": 3,
        "governed_median": 3,
        "diff": 0
      },
      "h10": {
        "baseline_median": 1,
        "governed_median": 1,
        "diff": 0
      }
    }
  }
}
```
