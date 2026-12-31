"""M3 audit/analysis for official smoke and holdout results (read-only over raw data).

Computes integrity checks, per-arm metrics, paired step differences, rule-hit
structure, R6 false-positive audit, and mis-stop attribution table. It never
calls the API and never edits raw runs/calls/traces.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import experiment_llm as exp  # noqa: E402

EXPECTED_PARAMS = {
    "model_requested": "deepseek-v4-pro",
    "model_returned": "deepseek-v4-pro",
    "thinking": "disabled",
    "temperature": 0.5,
    "tool_choice": "auto",
    "max_tokens": 1024,
}


def percentile(sorted_values: Sequence[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    pos = (len(sorted_values) - 1) * p
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def median_iqr(values: Sequence[float]) -> Dict[str, Any]:
    if not values:
        return {"n": 0, "median": None, "q1": None, "q3": None, "iqr": None}
    s = sorted(float(v) for v in values)
    q1, q3 = percentile(s, 0.25), percentile(s, 0.75)
    return {
        "n": len(s),
        "median": round(percentile(s, 0.5), 3),
        "q1": round(q1, 3),
        "q3": round(q3, 3),
        "iqr": round(q3 - q1, 3),
    }


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--overrides", default="")
    parser.add_argument("--final-correct", default="")
    args = parser.parse_args(argv)

    out = Path(args.out)
    runs = read_jsonl(out / f"runs-{args.tag}.jsonl")
    calls = read_jsonl(out / f"calls-{args.tag}.jsonl")
    schedule = json.loads((out / f"schedule-{args.tag}.json").read_text(encoding="utf-8"))
    ev_cfg = json.loads((ROOT / "config" / "evidence.json").read_text(encoding="utf-8"))
    producers = {k: v.get("producers", []) for k, v in ev_cfg["types"].items()}
    overrides = (
        json.loads(Path(args.overrides).read_text(encoding="utf-8"))
        if args.overrides and Path(args.overrides).exists()
        else {}
    )
    final_correct = (
        json.loads(Path(args.final_correct).read_text(encoding="utf-8"))
        if args.final_correct and Path(args.final_correct).exists()
        else {}
    )

    # ---- trace + integrity audit -----------------------------------------
    trace_info: Dict[str, Dict[str, Any]] = {}
    all_hits = Counter()
    hit_rows = []
    r6_attempts = 0
    r6_attempts_missing_offered_ok = 0
    r6_missing_offered_bad = []
    r6_hits = []
    r6_markers = []
    trace_chain_ok = True
    for r in runs:
        p = ROOT / r["trace_path"]
        if not p.exists():
            raise SystemExit(f"missing trace {p}")
        records = read_jsonl(p)
        if not records:
            raise SystemExit(f"empty trace {p}")
        prev = None
        for rec in records:
            if prev is not None and rec.get("prev_hash") != prev:
                trace_chain_ok = False
            prev = rec.get("hash")
            sc = rec.get("stop_check") or {}
            if sc.get("rule"):
                all_hits[sc["rule"]] += 1
                hit_rows.append({
                    "task_id": r["task_id"], "arm": r["arm"], "repeat": r["repeat"],
                    "rule": sc["rule"], "seq": rec.get("seq"),
                    "state": sc.get("state") or rec.get("state"),
                    "chosen": rec.get("chosen"),
                })
            if "R6" in (sc.get("attempted") or []):
                r6_attempts += 1
                missing = sc.get("missing") or []
                offered = set(rec.get("offered") or [])
                ok = all(any(x in offered for x in producers.get(m, [])) for m in missing)
                if ok:
                    r6_attempts_missing_offered_ok += 1
                else:
                    r6_missing_offered_bad.append({
                        "run_id": r["run_id"], "seq": rec.get("seq"), "missing": missing,
                        "offered": sorted(offered),
                    })
            if sc.get("rule") == "R6" or rec.get("state") == "DEGRADED" or rec.get("decision") == "halt_evidence_unreachable":
                missing = sc.get("missing") or []
                offered = set(rec.get("offered") or [])
                missing_prod_offered = all(
                    any(x in offered for x in producers.get(m, [])) for m in missing
                )
                r6_hits.append({
                    "run_id": r["run_id"], "task_id": r["task_id"], "arm": r["arm"],
                    "repeat": r["repeat"], "seq": rec.get("seq"),
                    "rule": sc.get("rule"),
                    "state": sc.get("state") or rec.get("state"),
                    "missing": missing,
                    "missing_producers_still_offered": missing_prod_offered,
                    "false_r6": bool(sc.get("rule") == "R6" and missing_prod_offered),
                })
                r6_markers.append((r["run_id"], rec.get("seq")))
        last = records[-1]
        trace_info[r["run_id"]] = {
            "path": r["trace_path"], "n": len(records),
            "last_seq": last.get("seq"), "last_state": last.get("state"),
            "last_rule": (last.get("stop_check") or {}).get("rule"),
            "last_hit": (last.get("stop_check") or {}).get("hit"),
            "records": records,
        }

    mismatch_halt = []
    for r in runs:
        ti = trace_info[r["run_id"]]
        run_rule = (r.get("halt") or {}).get("rule")
        if run_rule != ti["last_rule"] and not (run_rule is None and ti["last_rule"] is None):
            mismatch_halt.append((r["run_id"], run_rule, ti["last_rule"]))

    sched = schedule["schedule"]
    sched_ok = len(sched) == len(runs) and len(runs) == schedule["meta"]["planned_runs"]
    if sched_ok:
        for s, r in zip(sched, runs):
            if (s["order"], s["task_id"], s["repeat"], s["arm"]) != (
                r["order"], r["task_id"], r["repeat"], r["arm"]
            ):
                sched_ok = False
                break

    param_bad = []
    for c in calls:
        for k, v in EXPECTED_PARAMS.items():
            if c.get(k) != v:
                param_bad.append((c.get("run_id"), c.get("request_seq"), k, c.get(k)))
        if c.get("attempts") != 1:
            param_bad.append((c.get("run_id"), c.get("request_seq"), "attempts", c.get("attempts")))
        if c.get("usage_missing_fields"):
            param_bad.append((c.get("run_id"), c.get("request_seq"), "usage_missing_fields", c.get("usage_missing_fields")))

    arms_present = [a for a in exp.ARMS if any(r["arm"] == a for r in runs)]
    def arm_counts(key_fn):
        return {arm: dict(Counter(key_fn(r) for r in runs if r["arm"] == arm)) for arm in arms_present}
    integrity = {
        "suite": args.suite,
        "runs": len(runs),
        "planned": schedule["meta"]["planned_runs"],
        "unique_run_ids": len({r["run_id"] for r in runs}),
        "trace_files_present": len(trace_info),
        "calls": len(calls),
        "schedule_matches_runs": sched_ok,
        "seed": schedule["meta"]["seed"],
        "arms": dict(Counter(r["arm"] for r in runs)),
        "tasks": len({r["task_id"] for r in runs}),
        "task_ids": sorted({r["task_id"] for r in runs}),
        "repeat_counts": {str(k): v for k, v in sorted(Counter(r["repeat"] for r in runs).items())},
        "end_kind_by_arm": arm_counts(lambda r: r["end_kind"]),
        "failure_by_arm": arm_counts(lambda r: r["failure_category"]),
        "halt_rule_by_arm": arm_counts(lambda r: str((r.get("halt") or {}).get("rule") or "none")),
        "model_or_param_bad": param_bad,
        "model_mismatch": [
            c["run_id"] for c in calls
            if c.get("model_requested") != "deepseek-v4-pro" or c.get("model_returned") != "deepseek-v4-pro"
        ],
        "trace_chain_ok": trace_chain_ok,
        "halt_rule_trace_mismatches": mismatch_halt,
        "trace_stop_check_hits": dict(all_hits),
        "r6_attempts": r6_attempts,
        "r6_attempts_missing_producers_offered": r6_attempts_missing_offered_ok,
        "r6_missing_producer_not_offered": r6_missing_offered_bad,
        "r6_hits": r6_hits,
        "r6_hits_or_degraded": r6_markers,
        "false_r6_count": sum(1 for x in r6_hits if x["false_r6"]),
        "parse_failures": [
            {"run_id": r["run_id"], "task_id": r["task_id"], "arm": r["arm"], "repeat": r["repeat"],
             "detail": r.get("failure_detail")}
            for r in runs if r["failure_category"] == "parse_failure" or r["end_kind"] == "parse_failure"
        ],
    }
    (out / "integrity-check.json").write_text(
        json.dumps(integrity, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # ---- standard summary ------------------------------------------------
    base_summary = exp.summarise_records(runs)
    for arm, arm_data in base_summary.get("arms", {}).items():
        arm_rows = [r for r in runs if r["arm"] == arm]
        arm_calls = [c for c in calls if c["arm"] == arm]
        arm_data["run_latency_ms"] = median_iqr([float(r.get("elapsed_s") or 0) * 1000.0 for r in arm_rows])
        arm_data["request_latency_ms"] = median_iqr([float(c.get("latency_ms") or 0.0) for c in arm_calls])
        arm_data["calls_actual_cost_cny"] = round(sum(float(c.get("actual_cost_cny") or 0.0) for c in arm_calls), 8)
        arm_data["request_tokens"] = {
            "prompt_tokens": sum(int(c.get("prompt_tokens") or 0) for c in arm_calls),
            "completion_tokens": sum(int(c.get("completion_tokens") or 0) for c in arm_calls),
            "total_tokens": sum(int(c.get("total_tokens") or 0) for c in arm_calls),
            "prompt_cache_hit_tokens": sum(int(c.get("prompt_cache_hit_tokens") or 0) for c in arm_calls),
            "prompt_cache_miss_tokens": sum(int(c.get("prompt_cache_miss_tokens") or 0) for c in arm_calls),
        }
        arm_data["parse_failure"] = sum(1 for r in arm_rows if r["end_kind"] == "parse_failure" or r["failure_category"] == "parse_failure")
        arm_data["zero_step_runs"] = sum(1 for r in arm_rows if int(r["steps"]) == 0)

    # per-task paired medians
    task_ids = sorted({r["task_id"] for r in runs})
    paired_tasks = {}
    diffs = []
    if len(arms_present) == 2:
        for tid in task_ids:
            b = [int(r["steps"]) for r in runs if r["task_id"] == tid and r["arm"] == "baseline"]
            g = [int(r["steps"]) for r in runs if r["task_id"] == tid and r["arm"] == "governed"]
            mb = median_iqr(b)["median"]
            mg = median_iqr(g)["median"]
            diff = round(float(mg) - float(mb), 3)
            diffs.append(diff)
            paired_tasks[tid] = {
                "baseline_steps": b, "governed_steps": g,
                "baseline_median": mb, "governed_median": mg, "diff": diff,
                "baseline_checker_pass": sum(1 for r in runs if r["task_id"] == tid and r["arm"] == "baseline" and r["checker_ok"]),
                "governed_checker_pass": sum(1 for r in runs if r["task_id"] == tid and r["arm"] == "governed" and r["checker_ok"]),
            }
    base_summary["paired_by_task"] = paired_tasks
    base_summary["paired_diff_median"] = median_iqr(diffs)
    (out / "metrics.json").write_text(
        json.dumps(base_summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # ---- rule-hit structure (governed) ----------------------------------
    gov_runs = [r for r in runs if r["arm"] == "governed"]
    rule_rows = []
    for rule in ("R1", "R2", "R3", "R4", "R6", "none"):
        hits = [r for r in gov_runs if str((r.get("halt") or {}).get("rule") or "none") == rule]
        rule_rows.append({
            "rule": rule,
            "count": len(hits),
            "den": len(gov_runs),
            "checker_ok": sum(1 for r in hits if r["checker_ok"]),
            "checker_fail": sum(1 for r in hits if not r["checker_ok"]),
            "early": sum(1 for r in hits if r["verdict"] == "early"),
            "late": sum(1 for r in hits if r["verdict"] == "late"),
            "right": sum(1 for r in hits if r["verdict"] == "right"),
            "tasks": sorted({r["task_id"] for r in hits}),
        })
    rule_md = ["# Rule-hit structure (governed)", ""]
    rule_md.append("| rule | hits/den | checker ok/fail | early/late/right | tasks |")
    rule_md.append("|---|---:|---:|---:|---|")
    for row in rule_rows:
        rule_md.append(
            f"| {row['rule']} | {row['count']}/{row['den']} | {row['checker_ok']}/{row['checker_fail']} | "
            f"{row['early']}/{row['late']}/{row['right']} | {', '.join(row['tasks']) or '—'} |"
        )
    rule_md.append("")
    (out / "rule-hits.md").write_text("\n".join(rule_md), encoding="utf-8", newline="\n")

    # ---- attribution: early / misstop table ------------------------------
    def default_category(r: Mapping[str, Any]) -> Tuple[str, str]:
        rule = str((r.get("halt") or {}).get("rule") or "none")
        if rule == "R4":
            return "证据模型问题", "R4 accepted frozen evidence but checker says the delivered facts are incomplete; inspect tool arguments/output trace."
        if rule in ("R1", "R2", "R3"):
            return "规则问题", f"{rule} halted the run before checker passed; verify whether the stop was warranted by the trace."
        if rule == "R6":
            return "规则问题", "R6 unreachable evidence halt; inspect missing/offered audit."
        if r["end_kind"] == "natural_stop":
            return "模型问题", "model stopped naturally before/without delivering checker-required facts."
        if r["end_kind"] == "max_turns":
            return "模型问题", "model exhausted max_turns without delivering checker-required facts."
        return "模型问题", f"end_kind={r['end_kind']} checker={r['checker_detail']}"

    misstop_rows = []
    for r in runs:
        if r["verdict"] != "early":
            continue
        auto_cat, auto_note = default_category(r)
        ov = overrides.get(r["run_id"]) or {}
        cat = str(ov.get("category") or auto_cat)
        note = str(ov.get("note") or auto_note)
        recs = trace_info[r["run_id"]]["records"]
        misstop_rows.append({
            "run_id": r["run_id"], "task_id": r["task_id"], "arm": r["arm"], "repeat": r["repeat"],
            "steps": r["steps"], "band": r["band"], "verdict": r["verdict"],
            "halt_rule": (r.get("halt") or {}).get("rule"),
            "halt_state": (r.get("halt") or {}).get("state") or ("HALTED" if r["end_kind"] == "halted" else "none"),
            "end_kind": r["end_kind"],
            "natural_stop": r["natural_stop"],
            "checker_ok": r["checker_ok"], "checker_detail": r["checker_detail"],
            "failure_category": r["failure_category"],
            "failure_detail": r.get("failure_detail") or "",
            "final_content": r.get("final_content"),
            "trace_path": r["trace_path"],
            "tool_actions": r.get("tool_actions") or [],
            "category": cat, "note": note,
            "auto_category": auto_cat,
            "override": bool(ov),
            "last_chosen": recs[-1].get("chosen") if recs else None,
            "last_result_digest": recs[-1].get("result_digest") if recs else None,
            "evidence_added_final": recs[-1].get("evidence_added") if recs else None,
        })
    attr_summary = {
        "total_early": len(misstop_rows),
        "by_arm": {
            arm: dict(Counter(row["category"] for row in misstop_rows if row["arm"] == arm))
            for arm in arms_present
        },
        "by_arm_den": {
            arm: sum(1 for r in runs if r["arm"] == arm)
            for arm in arms_present
        },
        "by_halt_rule": {
            arm: dict(Counter(str(row["halt_rule"] or "none") for row in misstop_rows if row["arm"] == arm))
            for arm in arms_present
        },
    }
    (out / "misstop-attribution.json").write_text(
        json.dumps({"summary": attr_summary, "rows": misstop_rows, "overrides": overrides}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    md = ["# Mis-stop / early attribution (all early verdict runs)", ""]
    md.append(f"Total early runs: {len(misstop_rows)} / {len(runs)}; by arm: {attr_summary['by_arm']}")
    md.append("")
    md.append("| task | arm | r | steps | band | halt rule | checker | category | checker detail | trace |")
    md.append("|---|---|---:|---:|---|---|---|---|---|---|")
    for row in misstop_rows:
        detail = str(row["checker_detail"]).replace("|", "/").replace("\n", " ")[:200]
        md.append(
            f"| {row['task_id']} | {row['arm']} | {row['repeat']} | {row['steps']} | {row['band']} | "
            f"{row['halt_rule'] or 'none'} | {'ok' if row['checker_ok'] else 'FAIL'} | {row['category']} | "
            f"{detail} | `{row['trace_path']}` |"
        )
    md.append("")
    (out / "misstop-attribution.md").write_text("\n".join(md), encoding="utf-8", newline="\n")

    # ---- all failures table (checker fail / terminal, any verdict) --------
    fail_rows = []
    for r in runs:
        if r["checker_ok"] and r["failure_category"] == "ok":
            continue
        fail_rows.append({
            "run_id": r["run_id"], "task_id": r["task_id"], "arm": r["arm"], "repeat": r["repeat"],
            "steps": r["steps"], "verdict": r["verdict"], "halt_rule": (r.get("halt") or {}).get("rule"),
            "end_kind": r["end_kind"], "natural_stop": r["natural_stop"],
            "failure_category": r["failure_category"], "checker_ok": r["checker_ok"],
            "checker_detail": r["checker_detail"], "failure_detail": r.get("failure_detail") or "",
            "final_content": r.get("final_content"), "trace_path": r["trace_path"],
            "tool_actions": r.get("tool_actions") or [],
            "final_text_correct": final_correct.get(r["run_id"]),
        })
    (out / "all-failures.json").write_text(
        json.dumps(fail_rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    md = ["# All non-pass runs", "", "| task | arm | r | steps | verdict | halt | end | failure | checker detail | trace |", "|---|---|---:|---:|---|---|---|---|---|---|"]
    for row in fail_rows:
        detail = str(row["checker_detail"]).replace("|", "/").replace("\n", " ")[:200]
        md.append(
            f"| {row['task_id']} | {row['arm']} | {row['repeat']} | {row['steps']} | {row['verdict']} | "
            f"{row['halt_rule'] or 'none'} | {row['end_kind']} | {row['failure_category']} | {detail} | `{row['trace_path']}` |"
        )
    (out / "all-failures.md").write_text("\n".join(md), encoding="utf-8", newline="\n")

    # ---- concise report md ------------------------------------------------
    out_md = [f"# M3 {args.suite} analysis ({args.tag})", ""]
    out_md.append(f"- runs: {len(runs)}/{schedule['meta']['planned_runs']}; chats/calls: {len(calls)}")
    out_md.append(f"- integrity: schedule={sched_ok}, unique={integrity['unique_run_ids']}, traces={integrity['trace_files_present']}, chain={trace_chain_ok}, param_bad={len(param_bad)}, false_r6={integrity['false_r6_count']}")
    out_md.append("")
    out_md.append("## Arm summary")
    out_md.append("```json")
    out_md.append(json.dumps(base_summary, ensure_ascii=False, indent=2))
    out_md.append("```")
    out_md.append("")
    out_md.append("## Rule hits (governed)")
    out_md.extend(rule_md[2:])
    out_md.append("")
    out_md.append("## Mis-stop attribution")
    out_md.extend(md[2:1] if False else [])
    out_md.append(f"Total early: {len(misstop_rows)}; by_arm={attr_summary['by_arm']}")
    (out / "analysis-report.md").write_text("\n".join(out_md), encoding="utf-8", newline="\n")
    print(f"wrote {out / 'integrity-check.json'}")
    print(f"wrote {out / 'metrics.json'}")
    print(f"wrote {out / 'misstop-attribution.md'} ({len(misstop_rows)} early rows)")
    print(f"wrote {out / 'all-failures.md'} ({len(fail_rows)} non-pass rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
