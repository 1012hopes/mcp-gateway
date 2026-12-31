# M3 holdout analysis (holdout)

- runs: 100/100; chats/calls: 265
- integrity: schedule=True, unique=100, traces=100, chain=True, param_bad=0, false_r6=0

## Arm summary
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
        "q3": 1931.14,
        "iqr": 501.15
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
      },
      "run_latency_ms": {
        "n": 50,
        "median": 8013.0,
        "q1": 5479.75,
        "q3": 10201.5,
        "iqr": 4721.75
      },
      "calls_actual_cost_cny": 0.8079078,
      "request_tokens": {
        "prompt_tokens": 338597,
        "completion_tokens": 12414,
        "total_tokens": 351011,
        "prompt_cache_hit_tokens": 295936,
        "prompt_cache_miss_tokens": 42661
      },
      "parse_failure": 0,
      "zero_step_runs": 0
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
        "q1": 1507.848,
        "q3": 1802.173,
        "iqr": 294.325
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
      },
      "run_latency_ms": {
        "n": 50,
        "median": 5695.5,
        "q1": 4212.75,
        "q3": 9016.0,
        "iqr": 4803.25
      },
      "calls_actual_cost_cny": 0.5249658,
      "request_tokens": {
        "prompt_tokens": 251738,
        "completion_tokens": 9853,
        "total_tokens": 261591,
        "prompt_cache_hit_tokens": 230656,
        "prompt_cache_miss_tokens": 21082
      },
      "parse_failure": 0,
      "zero_step_runs": 0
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
  },
  "paired_by_task": {
    "h01": {
      "baseline_steps": [
        2,
        2,
        2,
        2,
        2
      ],
      "governed_steps": [
        2,
        2,
        2,
        2,
        2
      ],
      "baseline_median": 2.0,
      "governed_median": 2.0,
      "diff": 0.0,
      "baseline_checker_pass": 5,
      "governed_checker_pass": 5
    },
    "h02": {
      "baseline_steps": [
        1,
        3,
        3,
        3,
        3
      ],
      "governed_steps": [
        1,
        3,
        3,
        3,
        3
      ],
      "baseline_median": 3.0,
      "governed_median": 3.0,
      "diff": 0.0,
      "baseline_checker_pass": 5,
      "governed_checker_pass": 5
    },
    "h03": {
      "baseline_steps": [
        4,
        4,
        4,
        4,
        4
      ],
      "governed_steps": [
        4,
        4,
        4,
        4,
        4
      ],
      "baseline_median": 4.0,
      "governed_median": 4.0,
      "diff": 0.0,
      "baseline_checker_pass": 5,
      "governed_checker_pass": 5
    },
    "h04": {
      "baseline_steps": [
        1,
        1,
        1,
        1,
        1
      ],
      "governed_steps": [
        1,
        1,
        1,
        1,
        1
      ],
      "baseline_median": 1.0,
      "governed_median": 1.0,
      "diff": 0.0,
      "baseline_checker_pass": 5,
      "governed_checker_pass": 5
    },
    "h05": {
      "baseline_steps": [
        2,
        2,
        2,
        2,
        2
      ],
      "governed_steps": [
        2,
        2,
        2,
        2,
        2
      ],
      "baseline_median": 2.0,
      "governed_median": 2.0,
      "diff": 0.0,
      "baseline_checker_pass": 0,
      "governed_checker_pass": 0
    },
    "h06": {
      "baseline_steps": [
        3,
        3,
        5,
        2,
        3
      ],
      "governed_steps": [
        2,
        3,
        1,
        2,
        1
      ],
      "baseline_median": 3.0,
      "governed_median": 2.0,
      "diff": -1.0,
      "baseline_checker_pass": 5,
      "governed_checker_pass": 5
    },
    "h07": {
      "baseline_steps": [
        1,
        1,
        2,
        1,
        2
      ],
      "governed_steps": [
        1,
        1,
        1,
        1,
        1
      ],
      "baseline_median": 1.0,
      "governed_median": 1.0,
      "diff": 0.0,
      "baseline_checker_pass": 5,
      "governed_checker_pass": 5
    },
    "h08": {
      "baseline_steps": [
        1,
        1,
        1,
        1,
        1
      ],
      "governed_steps": [
        1,
        1,
        1,
        1,
        1
      ],
      "baseline_median": 1.0,
      "governed_median": 1.0,
      "diff": 0.0,
      "baseline_checker_pass": 5,
      "governed_checker_pass": 5
    },
    "h09": {
      "baseline_steps": [
        3,
        3,
        3,
        3,
        3
      ],
      "governed_steps": [
        3,
        3,
        3,
        3,
        2
      ],
      "baseline_median": 3.0,
      "governed_median": 3.0,
      "diff": 0.0,
      "baseline_checker_pass": 5,
      "governed_checker_pass": 5
    },
    "h10": {
      "baseline_steps": [
        1,
        1,
        1,
        1,
        1
      ],
      "governed_steps": [
        1,
        1,
        1,
        1,
        1
      ],
      "baseline_median": 1.0,
      "governed_median": 1.0,
      "diff": 0.0,
      "baseline_checker_pass": 5,
      "governed_checker_pass": 5
    }
  },
  "paired_diff_median": {
    "n": 10,
    "median": 0.0,
    "q1": 0.0,
    "q3": 0.0,
    "iqr": 0.0
  }
}
```

## Rule hits (governed)
| rule | hits/den | checker ok/fail | early/late/right | tasks |
|---|---:|---:|---:|---|
| R1 | 0/50 | 0/0 | 0/0/0 | — |
| R2 | 0/50 | 0/0 | 0/0/0 | — |
| R3 | 0/50 | 0/0 | 0/0/0 | — |
| R4 | 36/50 | 36/0 | 0/5/31 | h01, h02, h04, h06, h07, h08, h09, h10 |
| R6 | 0/50 | 0/0 | 0/0/0 | — |
| none | 14/50 | 9/5 | 5/9/0 | h03, h05, h09 |


## Mis-stop attribution
Total early: 10; by_arm={'baseline': {'模型问题': 5}, 'governed': {'模型问题': 5}}