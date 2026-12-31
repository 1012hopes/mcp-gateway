"""Build the M2.5 formal-v2 result report and v1 -> v2 comparison (zero API calls)."""
from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "results" / "llm-2026-12-31"
OUT = BASE / "m25" / "v2"
OUT.mkdir(parents=True, exist_ok=True)


def load_jsonl(p):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def percentile(sorted_values, p):
    if not sorted_values:
        return 0.0
    pos = (len(sorted_values) - 1) * p
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def iqr(values):
    if not values:
        return (0.0, 0.0)
    s = sorted(values)
    return (percentile(s, 0.25), percentile(s, 0.75))


def metrics(runs, calls, tag):
    by_arm = {}
    for arm in ("baseline", "governed"):
        rs = [r for r in runs if r["arm"] == arm]
        cs = [c for c in calls if c["arm"] == arm]
        steps = [r["steps"] for r in rs]
        q1, q3 = iqr(steps)
        req_lat = [c["latency_ms"] for c in cs]
        rq1, rq3 = iqr(req_lat)
        run_lat = [r["llm_totals"]["latency_ms"] for r in rs]
        rl1, rl3 = iqr(run_lat)
        ec = Counter(r["end_kind"] for r in rs)
        fc = Counter(r["failure_category"] for r in rs)
        hr = Counter(((r.get("halt") or {}).get("rule") or "none") for r in rs)
        hs = Counter(((r.get("halt") or {}).get("state") or "none") for r in rs)
        tok = {
            "prompt": sum(r["llm_totals"]["prompt_tokens"] for r in rs),
            "hit": sum(r["llm_totals"]["prompt_cache_hit_tokens"] for r in rs),
            "miss": sum(r["llm_totals"]["prompt_cache_miss_tokens"] for r in rs),
            "out": sum(r["llm_totals"]["completion_tokens"] for r in rs),
            "total": sum(r["llm_totals"]["total_tokens"] for r in rs),
            "requests": sum(r["llm_totals"]["model_requests"] for r in rs),
        }
        actual = sum(r["llm_totals"]["actual_cost_cny"] for r in rs)
        est = sum(r["llm_totals"]["estimated_cost_cny"] for r in rs)
        by_arm[arm] = {
            "planned": len(rs),
            "completed": len(rs),
            "checker_ok": sum(1 for r in rs if r["checker_ok"]),
            "natural_stop": sum(1 for r in rs if r.get("natural_stop")),
            "early": sum(1 for r in rs if r["verdict"] == "early"),
            "late": sum(1 for r in rs if r["verdict"] == "late"),
            "right": sum(1 for r in rs if r["verdict"] == "right"),
            "steps_median": statistics.median(steps),
            "steps_iqr": q3 - q1,
            "steps_n": len(steps),
            "tokens": tok,
            "actual_cny": actual,
            "estimated_cny": est,
            "req_lat_median": round(statistics.median(req_lat), 1) if req_lat else 0.0,
            "req_lat_iqr": round(rq3 - rq1, 1),
            "req_lat_n": len(req_lat),
            "run_lat_median": round(statistics.median(run_lat), 1) if run_lat else 0.0,
            "run_lat_iqr": round(rl3 - rl1, 1),
            "run_lat_n": len(run_lat),
            "end_kind": dict(ec),
            "failure": dict(fc),
            "halt_rules": dict(hr),
            "halt_states": dict(hs),
            "parse_detail": {
                "planned": len(rs),
                "parse_failure": ec.get("parse_failure", 0),
                "invalid_tool_call": ec.get("invalid_tool_call", 0),
                "truncated": ec.get("truncated", 0),
                "api_error": ec.get("api_error", 0),
                "model_mismatch": ec.get("model_mismatch", 0),
                "max_turns": ec.get("max_turns", 0),
            },
        }
    diffs = []
    per_task = []
    tasks = sorted({r["task_id"] for r in runs})
    for t in tasks:
        b = [r["steps"] for r in runs if r["task_id"] == t and r["arm"] == "baseline"]
        g = [r["steps"] for r in runs if r["task_id"] == t and r["arm"] == "governed"]
        bm = statistics.median(b)
        gm = statistics.median(g)
        d = gm - bm
        diffs.append(d)
        per_task.append((t, bm, gm, d))
    q1, q3 = iqr(diffs)
    paired = {
        "median_diff": statistics.median(diffs),
        "iqr": q3 - q1,
        "n": len(diffs),
        "per_task": per_task,
    }
    return {"tag": tag, "by_arm": by_arm, "paired": paired}


def arm_table(m):
    b = m["by_arm"]["baseline"]
    g = m["by_arm"]["governed"]
    rows = [
        ("completed / planned", f"{b['completed']}/{b['planned']}", f"{g['completed']}/{g['planned']}"),
        ("checker success rate", f"{b['checker_ok']}/{b['planned']} ({b['checker_ok']/b['planned']*100:.1f}%)", f"{g['checker_ok']}/{g['planned']} ({g['checker_ok']/g['planned']*100:.1f}%)"),
        ("natural stop proportion", f"{b['natural_stop']}/{b['planned']} ({b['natural_stop']/b['planned']*100:.1f}%)", f"{g['natural_stop']}/{g['planned']} ({g['natural_stop']/g['planned']*100:.1f}%)"),
        ("misstop / early rate", f"{b['early']}/{b['planned']} ({b['early']/b['planned']*100:.1f}%)", f"{g['early']}/{g['planned']} ({g['early']/g['planned']*100:.1f}%)"),
        ("stopped late rate", f"{b['late']}/{b['planned']} ({b['late']/b['planned']*100:.1f}%)", f"{g['late']}/{g['planned']} ({g['late']/g['planned']*100:.1f}%)"),
        ("stopped right rate", f"{b['right']}/{b['planned']} ({b['right']/b['planned']*100:.1f}%)", f"{g['right']}/{g['planned']} ({g['right']/g['planned']*100:.1f}%)"),
        ("steps (tool calls) median (IQR)", f"{b['steps_median']:.2f} (IQR {b['steps_iqr']:.2f}; n={b['steps_n']})", f"{g['steps_median']:.2f} (IQR {g['steps_iqr']:.2f}; n={g['steps_n']})"),
        ("token sums", f"prompt {b['tokens']['prompt']} (hit {b['tokens']['hit']} / miss {b['tokens']['miss']}), out {b['tokens']['out']}, total {b['tokens']['total']}, req {b['tokens']['requests']}", f"prompt {g['tokens']['prompt']} (hit {g['tokens']['hit']} / miss {g['tokens']['miss']}), out {g['tokens']['out']}, total {g['tokens']['total']}, req {g['tokens']['requests']}"),
        ("actual usage cost CNY", f"{b['actual_cny']:.6f}", f"{g['actual_cny']:.6f}"),
        ("conservative estimated cost CNY", f"{b['estimated_cny']:.6f}", f"{g['estimated_cny']:.6f}"),
        ("request latency ms median (IQR)", f"{b['req_lat_median']:.1f} (IQR {b['req_lat_iqr']:.1f}; n={b['req_lat_n']})", f"{g['req_lat_median']:.1f} (IQR {g['req_lat_iqr']:.1f}; n={g['req_lat_n']})"),
        ("run total latency ms median (IQR)", f"{b['run_lat_median']:.1f} (IQR {b['run_lat_iqr']:.1f}; n={b['run_lat_n']})", f"{g['run_lat_median']:.1f} (IQR {g['run_lat_iqr']:.1f}; n={g['run_lat_n']})"),
        ("failure categories", json.dumps(b["failure"], ensure_ascii=False), json.dumps(g["failure"], ensure_ascii=False)),
        ("halt rules", json.dumps(b["halt_rules"], ensure_ascii=False), json.dumps(g["halt_rules"], ensure_ascii=False)),
        ("halt states", json.dumps(b["halt_states"], ensure_ascii=False), json.dumps(g["halt_states"], ensure_ascii=False)),
        ("parse failure detail", json.dumps(b["parse_detail"], ensure_ascii=False), json.dumps(g["parse_detail"], ensure_ascii=False)),
    ]
    lines = ["| metric | baseline | governed |", "|---|---|---|"]
    for a, bv, gv in rows:
        lines.append(f"| {a} | {bv} | {gv} |")
    return "\n".join(lines)


v1_runs = load_jsonl(BASE / "runs-formal.jsonl")
v1_calls = load_jsonl(BASE / "calls-formal.jsonl")
v2_runs = load_jsonl(BASE / "runs-formal-v2.jsonl")
v2_calls = load_jsonl(BASE / "calls-formal-v2.jsonl")
m1 = metrics(v1_runs, v1_calls, "formal")
m2 = metrics(v2_runs, v2_calls, "formal-v2")
(OUT / "metrics-v2.json").write_text(json.dumps(m2, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
(OUT / "metrics-v1-v2.json").write_text(json.dumps({"v1": m1, "v2": m2}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

analysis = json.loads((OUT / "m25-analysis.json").read_text(encoding="utf-8"))
rule_md = (OUT / "rule-hits-v2.md").read_text(encoding="utf-8")
att_summary = (OUT / "misstop-attribution-v2.md").read_text(encoding="utf-8")
# keep summary section only for the main report
att_summary_part = att_summary.split("## Per-case attribution table")[0].strip()
interp_path = OUT / "interpretation-v2.md"
interp = interp_path.read_text(encoding="utf-8").strip() if interp_path.exists() else "(待人工复核后填写：可归因于修复的变化 vs 随机波动)"

b1, g1 = m1["by_arm"]["baseline"], m1["by_arm"]["governed"]
b2, g2 = m2["by_arm"]["baseline"], m2["by_arm"]["governed"]
comp_rows = [
    ("checker success", f"{b1['checker_ok']}/100", f"{b2['checker_ok']}/100", f"{g1['checker_ok']}/100", f"{g2['checker_ok']}/100"),
    ("total tool calls (steps sum)", f"{sum(r['steps'] for r in v1_runs if r['arm']=='baseline')}", f"{sum(r['steps'] for r in v2_runs if r['arm']=='baseline')}", f"{sum(r['steps'] for r in v1_runs if r['arm']=='governed')}", f"{sum(r['steps'] for r in v2_runs if r['arm']=='governed')}"),
    ("model requests", f"{b1['tokens']['requests']}", f"{b2['tokens']['requests']}", f"{g1['tokens']['requests']}", f"{g2['tokens']['requests']}"),
    ("prompt tokens hit / miss", f"{b1['tokens']['hit']} / {b1['tokens']['miss']}", f"{b2['tokens']['hit']} / {b2['tokens']['miss']}", f"{g1['tokens']['hit']} / {g1['tokens']['miss']}", f"{g2['tokens']['hit']} / {g2['tokens']['miss']}"),
    ("output tokens", f"{b1['tokens']['out']}", f"{b2['tokens']['out']}", f"{g1['tokens']['out']}", f"{g2['tokens']['out']}"),
    ("actual usage CNY", f"{b1['actual_cny']:.6f}", f"{b2['actual_cny']:.6f}", f"{g1['actual_cny']:.6f}", f"{g2['actual_cny']:.6f}"),
    ("conservative estimate CNY", f"{b1['estimated_cny']:.6f}", f"{b2['estimated_cny']:.6f}", f"{g1['estimated_cny']:.6f}", f"{g2['estimated_cny']:.6f}"),
    ("early / late / right", f"{b1['early']}/{b1['late']}/{b1['right']}", f"{b2['early']}/{b2['late']}/{b2['right']}", f"{g1['early']}/{g1['late']}/{g1['right']}", f"{g2['early']}/{g2['late']}/{g2['right']}"),
    ("natural stop", f"{b1['natural_stop']}/100", f"{b2['natural_stop']}/100", f"{g1['natural_stop']}/100", f"{g2['natural_stop']}/100"),
    ("halt rules", json.dumps(b1["halt_rules"], ensure_ascii=False), json.dumps(b2["halt_rules"], ensure_ascii=False), json.dumps(g1["halt_rules"], ensure_ascii=False), json.dumps(g2["halt_rules"], ensure_ascii=False)),
    ("parse_failure / max_turns", f"{b1['parse_detail']['parse_failure']} / {b1['parse_detail']['max_turns']}", f"{b2['parse_detail']['parse_failure']} / {b2['parse_detail']['max_turns']}", f"{g1['parse_detail']['parse_failure']} / {g1['parse_detail']['max_turns']}", f"{g2['parse_detail']['parse_failure']} / {g2['parse_detail']['max_turns']}"),
]
comp_md = [
    "| metric | baseline v1 | baseline v2 | governed v1 | governed v2 |",
    "|---|---:|---:|---:|---:|",
]
paired_note = (
    f"配对差中位数（20 任务配对差的中位数与 IQR）：v1 = {m1['paired']['median_diff']:.2f} (IQR {m1['paired']['iqr']:.2f})，"
    f"v2 = {m2['paired']['median_diff']:.2f} (IQR {m2['paired']['iqr']:.2f})；n=20 tasks。"
)
for metric, a, b, c, d in comp_rows:
    comp_md.append(f"| {metric} | {a} | {b} | {c} | {d} |")
comp_md = "\n".join(comp_md)

ledger = json.loads((BASE / "BUDGET_LEDGER.json").read_text(encoding="utf-8"))
report = [
    "# M2.5 R2/R4 修复与 formal-v2 整臂重跑 — 结果报告（脚本生成）",
    "",
    "口径：20 任务 × baseline/governed × 5 次 = 200 次计划/实际运行，全部落盘并计入分母；不重跑、不挑数。v1（`tag=formal`）与 v2（`tag=formal-v2`）分别统计、并列呈现，绝不混合；旧确定性口径（M0 182→65）另在 `results/table.md` 与 `m25/deterministic-table.md` 分开。",
    "",
    "## 1. v2 数据完整性与账本",
    "",
    f"- runs={analysis['integrity']['runs']}/200，unique_run_ids={analysis['integrity']['unique_run_ids']}，trace_files_present={analysis['integrity']['trace_files_present']}，calls={analysis['integrity']['calls']}，schedule_matches_runs={analysis['integrity']['schedule_matches_runs']}，seed={analysis['integrity']['seed']}。",
    f"- arms={analysis['integrity']['arms']}，tasks={analysis['integrity']['tasks']}，repeat_counts={analysis['integrity']['repeat_counts']}。",
    f"- model_or_param_bad={analysis['integrity']['model_or_param_bad']}；model_mismatch={analysis['integrity']['model_mismatch']}；trace_chain_ok={analysis['integrity']['trace_chain_ok']}；halt_rule_trace_mismatches={analysis['integrity']['halt_rule_trace_mismatches']}。",
    f"- trace stop_check 命中={analysis['integrity']['trace_stop_check_hits']}；R6 attempts={analysis['integrity']['r6_attempts']}，missing 生产工具仍在 offered={analysis['integrity']['r6_attempts_missing_producers_offered']}/{analysis['integrity']['r6_attempts']}，R6 hits={analysis['integrity']['r6_hits']}，false R6={analysis['integrity']['false_r6_count']}。",
    f"- 账本 v2 实际累计={ledger.get('actual_spent_cny'):.7f} 元（上限 {ledger.get('budget_cap_cny'):.0f} 元）；actual_responses={ledger.get('actual_responses')}；gate_checks={ledger.get('gate_checks')}；gate_blocks={ledger.get('gate_blocks')}；prompt_tokens={ledger.get('prompt_tokens')}；completion_tokens={ledger.get('completion_tokens')}；hit={ledger.get('prompt_cache_hit_tokens')}；miss={ledger.get('prompt_cache_miss_tokens')}。",
    "",
    "## 2. v2 结果表（全文，主/次终点分子分母齐全）",
    "",
    "### 2.1 各臂汇总（分母=该臂计划运行数 100；延迟为客户端墙钟，每次请求含网络与重试退避，不含工具执行）",
    "",
    arm_table(m2),
    "",
    "### 2.2 主终点配对差（20 任务配对差的中位数与 IQR）",
    "",
    f"- 每任务工具调用中位数的配对差 `median(governed) − median(baseline)` 的中位数 = **{m2['paired']['median_diff']:.2f}**（IQR {m2['paired']['iqr']:.2f}，n={m2['paired']['n']} tasks）。",
    "",
    "| task | baseline median | governed median | diff (gov-base) |",
    "|---|---:|---:|---:|",
]
for t, bm, gm, d in m2["paired"]["per_task"]:
    report.append(f"| {t} | {bm:.1f} | {gm:.1f} | {d:+.1f} |")
report += [
    "",
    "### 2.3 v1 → v2 对照表",
    "",
    comp_md,
    "",
    paired_note,
    "",
    "## 3. 规则命中结构与假 R6 核查",
    "",
    rule_md,
    "",
    "## 4. v2 误停三分类归因摘要（逐条表见 `results/llm-2026-12-31/m25/v2/misstop-attribution-v2.md` 与 `.json`）",
    "",
    att_summary_part,
    "",
    "## 5. v1→v2 变化解读（不报 p 值、不宣称显著）",
    "",
    interp,
    "",
    "## 6. 确定性复算（零付费旧口径，与真 LLM 分开）",
    "",
    "- M0 旧表 `results/table.md` 保留不覆盖：baseline 182 calls、governed 65 calls、governed 20/20 right、0/20 early、0/20 late。",
    "- M2.5 确定性全表 `results/llm-2026-12-31/m25/deterministic-table.md`：baseline 182 calls、governed 89 calls、governed right 14/20、early 0/20、late 6/20；6 条对抗型任务由 3 步 R2 变 7 步 R2（各 +4 calls），14 条生产型 R4 结果不变。",
    "- M2.5 消融 `results/llm-2026-12-31/m25/ablation/ablation-table.md`：full_control/without_R1/without_R3/without_R6 = 14/20 right、0/20 early、6/20 late、89 calls（旧 20/20、0/20、65）；without_R2 = 14/20 right、0/20 early、6/20 late、108 calls（旧 14/20、6/20、108）；without_R4 = 0/20 right、0/20 early、20/20 late、103 calls（旧 6/20、0/20、14/20、79）。差异全部归因于 R2 默认窗口 2→4 使 6 条对抗型多走 4 步；证据内容验收未改变确定性计划查询的 R4 命中。",
    "",
]
(OUT / "M2.5-REPORT.md").write_text("\n".join(report), encoding="utf-8", newline="\n")
print("wrote", OUT / "M2.5-REPORT.md")
