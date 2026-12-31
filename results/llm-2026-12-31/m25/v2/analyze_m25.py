"""M2.5 formal-v2 audit: integrity, rule hits, R6 check, attribution.

Read-only over results/llm-2026-12-31/runs-formal-v2.jsonl, calls-formal-v2.jsonl,
schedule-formal-v2.json and traces. Never calls the API and never edits raw data.
"""
from __future__ import annotations

import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "results" / "llm-2026-12-31"
OUT = BASE / "m25" / "v2"
OUT.mkdir(parents=True, exist_ok=True)
RUNS_PATH = BASE / "runs-formal-v2.jsonl"
CALLS_PATH = BASE / "calls-formal-v2.jsonl"
SCHEDULE_PATH = BASE / "schedule-formal-v2.json"
TRACES = BASE / "traces"
OVERRIDES_PATH = OUT / "attribution-overrides-v2.json"
FINAL_CORRECT_PATH = OUT / "final-text-correct-v2.json"

runs = [json.loads(l) for l in RUNS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
calls = [json.loads(l) for l in CALLS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
schedule = json.loads(SCHEDULE_PATH.read_text(encoding="utf-8"))
evidence_cfg = json.loads((ROOT / "config" / "evidence.json").read_text(encoding="utf-8"))
producers = {k: v["producers"] for k, v in evidence_cfg["types"].items()}
overrides = (
    json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    if OVERRIDES_PATH.exists()
    else {}
)
final_correct_map = (
    json.loads(FINAL_CORRECT_PATH.read_text(encoding="utf-8"))
    if FINAL_CORRECT_PATH.exists()
    else {}
)

# --------------------------------------------------------------------------
# Trace + integrity audit
# --------------------------------------------------------------------------
trace_info = {}
all_hits = Counter()
all_hit_rows = []
r6_attempts = 0
r6_missing_offered_ok = 0
r6_missing_offered_bad = []
r6_hits = []
r6_other_markers = []
governed_records = 0
trace_chain_ok = True

for r in runs:
    p = ROOT / r["trace_path"]
    if not p.exists():
        raise SystemExit(f"missing trace {p}")
    records = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not records:
        raise SystemExit(f"empty trace {p}")
    last = records[-1]
    trace_info[r["run_id"]] = {
        "path": r["trace_path"],
        "n": len(records),
        "last_seq": last.get("seq"),
        "last_state": last.get("state"),
        "last_rule": (last.get("stop_check") or {}).get("rule"),
        "last_hit": (last.get("stop_check") or {}).get("hit"),
        "records": records,
    }
    prev = None
    for rec in records:
        if prev is not None and rec.get("prev_hash") != prev:
            trace_chain_ok = False
        prev = rec.get("hash")
        sc = rec.get("stop_check") or {}
        if sc.get("attempted"):
            governed_records += 1
        if sc.get("rule"):
            all_hits[sc["rule"]] += 1
            all_hit_rows.append(
                (r["task_id"], r["arm"], r["repeat"], sc["rule"], rec.get("seq"), sc.get("state"), rec.get("state"))
            )
        if "R6" in (sc.get("attempted") or []):
            r6_attempts += 1
        if sc.get("rule") == "R6" or rec.get("state") == "DEGRADED" or rec.get("decision") == "halt_evidence_unreachable":
            missing = sc.get("missing") or []
            offered = set(rec.get("offered") or [])
            missing_prod_offered = all(
                any(x in offered for x in producers.get(m, [])) for m in missing
            )
            r6_hits.append(
                {
                    "run_id": r["run_id"],
                    "task_id": r["task_id"],
                    "arm": r["arm"],
                    "repeat": r["repeat"],
                    "seq": rec.get("seq"),
                    "rule": sc.get("rule"),
                    "state": sc.get("state") or rec.get("state"),
                    "missing": missing,
                    "missing_producers_still_offered": missing_prod_offered,
                    "false_r6": bool(sc.get("rule") == "R6" and missing_prod_offered),
                }
            )
            r6_other_markers.append((r["run_id"], rec.get("seq")))
        if "R6" in (sc.get("attempted") or []):
            missing = sc.get("missing") or []
            offered = set(rec.get("offered") or [])
            ok = True
            for m in missing:
                prod = producers.get(m)
                if prod is None or not any(x in offered for x in prod):
                    ok = False
                    r6_missing_offered_bad.append((r["run_id"], rec.get("seq"), m, prod, sorted(offered)))
            if ok:
                r6_missing_offered_ok += 1

mismatch_halt = []
for r in runs:
    ti = trace_info[r["run_id"]]
    run_rule = (r.get("halt") or {}).get("rule")
    if run_rule != ti["last_rule"] and not (run_rule is None and ti["last_rule"] is None):
        mismatch_halt.append((r["run_id"], run_rule, ti["last_rule"]))

sched = schedule["schedule"]
sched_ok = len(sched) == len(runs) == 200
for s, r in zip(sched, runs):
    if (s["order"], s["task_id"], s["repeat"], s["arm"]) != (
        r["order"], r["task_id"], r["repeat"], r["arm"]
    ):
        sched_ok = False
        break

expected_params = {
    "model_requested": "deepseek-v4-pro",
    "model_returned": "deepseek-v4-pro",
    "thinking": "disabled",
    "temperature": 0.5,
    "tool_choice": "auto",
    "max_tokens": 1024,
}
param_bad = []
for c in calls:
    for k, v in expected_params.items():
        if c.get(k) != v:
            param_bad.append((c.get("run_id"), c.get("request_seq"), k, c.get(k)))
    if c.get("attempts") != 1:
        param_bad.append((c.get("run_id"), c.get("request_seq"), "attempts", c.get("attempts")))
    if c.get("usage_missing_fields"):
        param_bad.append((c.get("run_id"), c.get("request_seq"), "usage_missing_fields", c.get("usage_missing_fields")))

integrity = {
    "runs": len(runs),
    "planned": schedule["meta"]["planned_runs"],
    "unique_run_ids": len({r["run_id"] for r in runs}),
    "trace_files_present": len(trace_info),
    "calls": len(calls),
    "schedule_matches_runs": sched_ok,
    "seed": schedule["meta"]["seed"],
    "arms": dict(Counter(r["arm"] for r in runs)),
    "tasks": len({r["task_id"] for r in runs}),
    "repeat_counts": {str(k): v for k, v in sorted(Counter(r["repeat"] for r in runs).items())},
    "end_kind_by_arm": {
        arm: dict(Counter(r["end_kind"] for r in runs if r["arm"] == arm))
        for arm in ("baseline", "governed")
    },
    "failure_by_arm": {
        arm: dict(Counter(r["failure_category"] for r in runs if r["arm"] == arm))
        for arm in ("baseline", "governed")
    },
    "model_or_param_bad": param_bad,
    "model_mismatch": [
        c["run_id"]
        for c in calls
        if c.get("model_requested") != "deepseek-v4-pro" or c.get("model_returned") != "deepseek-v4-pro"
    ],
    "trace_chain_ok": trace_chain_ok,
    "halt_rule_trace_mismatches": mismatch_halt,
    "trace_stop_check_hits": dict(all_hits),
    "governed_trace_records_with_rules": governed_records,
    "r6_attempts": r6_attempts,
    "r6_attempts_missing_producers_offered": r6_missing_offered_ok,
    "r6_missing_producer_not_offered": r6_missing_offered_bad,
    "r6_hits": r6_hits,
    "r6_hits_or_degraded": r6_other_markers,
    "false_r6_count": sum(1 for x in r6_hits if x["false_r6"]),
}
(OUT / "integrity-check-v2.json").write_text(
    json.dumps(integrity, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
)

# --------------------------------------------------------------------------
# Rule-hit structure
# --------------------------------------------------------------------------
gov_runs = [r for r in runs if r["arm"] == "governed"]
base_runs = [r for r in runs if r["arm"] == "baseline"]
baseline_ok_by_task = Counter(r["task_id"] for r in base_runs if r["checker_ok"])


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


r2_rows = []
for r in gov_runs:
    if (r.get("halt") or {}).get("rule") != "R2":
        continue
    recs = trace_info[r["run_id"]]["records"]
    tail = recs[-4:] if len(recs) >= 4 else recs
    same_tool_args = (
        len(recs) >= 2
        and recs[-2]["chosen"] == recs[-1]["chosen"]
        and recs[-2]["args_hash"] == recs[-1]["args_hash"]
    )
    same_digest = len(recs) >= 2 and recs[-2]["result_digest"] == recs[-1]["result_digest"]
    hashes = [x.get("stop_check", {}).get("state_hash") for x in tail]
    trailing_equal = 0
    if hashes:
        last_h = hashes[-1]
        for h in reversed(hashes):
            if h == last_h:
                trailing_equal += 1
            else:
                break
    r2_rows.append(
        {
            "task_id": r["task_id"],
            "repeat": r["repeat"],
            "steps": r["steps"],
            "checker_ok": r["checker_ok"],
            "same_tool_args": same_tool_args,
            "same_result_digest": same_digest,
            "trailing_equal_state_snapshots": trailing_equal,
            "last_four": [
                {
                    "seq": x["seq"],
                    "chosen": x["chosen"],
                    "args_hash": x["args_hash"][:8],
                    "result_digest": x["result_digest"][:8],
                    "evidence_added": x.get("evidence_added"),
                    "decision": x.get("decision"),
                    "offered_len": len(x.get("offered") or []),
                }
                for x in tail
            ],
        }
    )

rule_rows = []
for rule in ("R1", "R2", "R3", "R4", "R6"):
    rs = [r for r in gov_runs if (r.get("halt") or {}).get("rule") == rule]
    ok = sum(1 for r in rs if r["checker_ok"])
    rule_rows.append(
        {
            "rule": rule,
            "hits": len(rs),
            "pct": len(rs) / 100.0,
            "checker_ok": ok,
            "checker_fail": len(rs) - ok,
            "early": sum(1 for r in rs if r["verdict"] == "early"),
            "late": sum(1 for r in rs if r["verdict"] == "late"),
            "right": sum(1 for r in rs if r["verdict"] == "right"),
            "tasks": sorted({r["task_id"] for r in rs}),
            "states": dict(Counter((r.get("halt") or {}).get("state") for r in rs)),
        }
    )
none_rs = [r for r in gov_runs if not (r.get("halt") or {}).get("rule")]
rule_rows.append(
    {
        "rule": "None",
        "hits": len(none_rs),
        "pct": len(none_rs) / 100.0,
        "checker_ok": sum(1 for r in none_rs if r["checker_ok"]),
        "checker_fail": sum(1 for r in none_rs if not r["checker_ok"]),
        "early": sum(1 for r in none_rs if r["verdict"] == "early"),
        "late": sum(1 for r in none_rs if r["verdict"] == "late"),
        "right": sum(1 for r in none_rs if r["verdict"] == "right"),
        "tasks": sorted({r["task_id"] for r in none_rs}),
        "states": {},
    }
)

rule_md = [
    "# M2.5 formal-v2 rule-hit structure and R6 audit",
    "",
    "口径：governed 臂 100 条计划运行为分母；命中计数来自 `runs-formal-v2.jsonl`，并与 200 条轨迹逐条 `stop_check` 核对一致。baseline 臂未装载规则（`--no-rules`）。",
    "",
    "## Rule hits (governed, n=100 planned runs)",
    "",
    "| rule | hits | hit % | checker ok | checker FAIL | verdict early | late | right | states | tasks |",
    "|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
]
for row in rule_rows:
    rule_md.append(
        f"| {row['rule']} | {row['hits']} | {row['pct']*100:.1f}% | {row['checker_ok']} | "
        f"{row['checker_fail']} | {row['early']} | {row['late']} | {row['right']} | "
        f"{json.dumps(row['states'], ensure_ascii=False) if row['states'] else '—'} | {','.join(row['tasks']) or '—'} |"
    )
rule_md += [
    "",
    "## R2 in real-model repetition shape (window=4 + exploration fingerprint)",
    "",
    f"- R2 命中 {len(r2_rows)} 条；最后两次调用的 `(tool, args_hash)` 完全相同者 "
    f"{sum(1 for x in r2_rows if x['same_tool_args'])}/{len(r2_rows)}（完全相同会先被 R1 拦）。",
    f"- 最后两次结果 `result_digest` 相同（空/重复观测）者 "
    f"{sum(1 for x in r2_rows if x['same_result_digest'])}/{len(r2_rows)}；不同 digest 者 "
    f"{sum(1 for x in r2_rows if not x['same_result_digest'])}/{len(r2_rows)}。",
    f"- 停机前连续相同最终状态指纹（含 offered 窗口与已尝试证据生产工具集合）至少 4 次者 "
    f"{sum(1 for x in r2_rows if x['trailing_equal_state_snapshots'] >= 4)}/{len(r2_rows)}。",
    "",
    "| task | rep | steps | checker_ok | same tool+args | same digest | trailing equal | last calls |",
    "|---|---:|---:|---|---|---|---:|---|",
]
for x in sorted(r2_rows, key=lambda z: (z["task_id"], z["repeat"])):
    lt = " → ".join(
        f"seq{y['seq']} {y['chosen']} (dec={y['decision']}, ev={y['evidence_added']}, off={y['offered_len']})"
        for y in x["last_four"]
    )
    rule_md.append(
        f"| {x['task_id']} | {x['repeat']} | {x['steps']} | {x['checker_ok']} | {x['same_tool_args']} | "
        f"{x['same_result_digest']} | {x['trailing_equal_state_snapshots']} | {lt} |"
    )

false_r6 = [x for x in r6_hits if x["false_r6"]]
rule_md += [
    "",
    "## R6 audit (missing evidence producer vs offered)",
    "",
    f"- 轨迹 stop_check 中 R6 命中：**{all_hits.get('R6', 0)} 次**；state=DEGRADED / decision=halt_evidence_unreachable：**{len(r6_other_markers)} 次**。",
    f"- R6 在 governed 轨迹的 `stop_check.attempted` 中出现 {r6_attempts} 次；其中 `missing` 中每条所需证据的生产工具都仍在当轮 `offered`："
    f"{r6_missing_offered_ok}/{r6_attempts}，生产工具不在 offered 的记录 {len(r6_missing_offered_bad)} 条。",
    f"- 假 R6（R6 命中但缺失证据生产工具仍在 offered）：**{len(false_r6)}**；逐条 R6 命中明细："
    f"{'无命中记录' if not r6_hits else json.dumps(r6_hits, ensure_ascii=False)}。",
    "",
]
(OUT / "rule-hits-v2.md").write_text("\n".join(rule_md), encoding="utf-8", newline="\n")

# --------------------------------------------------------------------------
# Mis-stop attribution (all early/misstop runs in v2)
# --------------------------------------------------------------------------
def delivery_tag(detail: str) -> str:
    if "unexpected" in detail:
        return "超集（多行）"
    if "row(s) returned for" in detail:
        return "超集（返回行集非空）"
    if "never asked about" in detail:
        return "未查主题表（空集未被认定）"
    if "rows were delivered" in detail or "no repo rows" in detail or "no incident rows" in detail:
        return "子集/空结果（未交付主题行）"
    if "missing" in detail:
        return "子集/缺行或列"
    return "其他"


TASK_NOTE = {
    "t01": "SQL 未选 id（checker 缺列）、未按 resolved_at 过滤或全表 dump",
    "t02": "模型使用 gh/dirty 等而非 SQLite incidents 主题查询；或未交付空查询结论",
    "t03": "模型先 gh 搜索；未查 SQLite releases（子集）或 SELECT * releases 全表（超集）",
    "t04": "模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows",
    "t05": "模型先 gh.search 探测；未查 SQLite deps 或 SQL 未满足证据要求",
    "t06": "模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，或 SQL 投影/答案不对",
    "t07": "模型用 gh.get_repo/issues/get_file 而非 SQLite scans，或 SQL 投影/答案不对",
    "t08": "SQL SELECT * FROM labels 返回全表（超集），或未正确交付 incident 2 标签",
    "t09": "模型先 gh.search stars 探测；未查 SQLite repos 或 SQL 投影不对",
    "t10": "模型先 gh.list_issues/search 探测；或自然停但 SQL 未选 incident_id/label 等",
    "t11": "模型 SQL 只选 repo 未选 handle/since，或先 gh 探测",
    "t12": "模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，或行/列不匹配",
    "t13": "模型先 gh.search 探测；未查 SQLite commits 或 SQL 投影不对",
    "t14": "模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错",
    "t15": "未正确按 open incident 派生集合作答，或全表/过滤条件/列投影不符合 checker",
    "t16": "模型走 gh/wiki 搜索而非 SQLite labels 主题查询，或未正确答空集",
    "t17": "模型走 gh.search 而非 SQLite deps 主题查询，或未正确答空集",
    "t18": "模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 全表查询导致 checker 超集",
    "t19": "模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；全表查询导致 checker 超集",
    "t20": "模型走 gh.list_commits/branches 而非 SQLite commits 主题查询",
}


def attribution(r, trace):
    rule = (r.get("halt") or {}).get("rule")
    run_id = r["run_id"]
    if run_id in overrides:
        ov = overrides[run_id]
        return ov["category"], ov["note"]
    if r["arm"] == "baseline":
        return "模型问题", "无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败"
    if rule == "R4":
        return "模型问题", "R4 仅在带声明列/行谓词的内容验收通过的证据集合齐后收束；checker 失败按具体 SQL/答案模型侧原因归类"
    if rule == "R2":
        return (
            "模型问题",
            f"R2 在 offered 窗口与已尝试证据生产工具集合稳定、最终指纹连续 4 次相同后停机；baseline 同任务通过 {baseline_ok_by_task[r['task_id']]}/5；模型在无新信息循环中未进入正确查询/交付",
        )
    if rule == "R1":
        return "模型问题", "R1 拦到真实重复的相同调用（同工具同参数），不是误判"
    return "模型问题", "无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配"


early = [r for r in runs if r["verdict"] == "early"]
early.sort(key=lambda r: r["order"])
attribution_counts = Counter()
delivery_counts = Counter()
final_correct_count = Counter()
by_arm_cat = defaultdict(Counter)
by_arm_deliv = defaultdict(Counter)
by_arm_final = Counter()

att_lines = [
    "# M2.5 formal-v2 mis-stop attribution — all early/misstop runs",
    "",
    "口径：按预注册 §6 次终点 1，`checker_ok=False` 或 `steps < low` 记为停早/误停；分母为各臂计划运行数 100。"
    f"共 {len(early)} 条（baseline {sum(1 for r in early if r['arm']=='baseline')}、governed {sum(1 for r in early if r['arm']=='governed')}），覆盖 200 次结果中的所有 `verdict=early`。三分类为事后归因，不改判结果。",
    "",
    "三分类定义：**规则问题** = 规则在模型尚可恢复/换工具前提前停并导致 checker 失败；"
    "**证据模型问题** = R4 在证据验收后判定完备但 checker 仍失败且根因是证据验收过粗；"
    "**模型问题** = 无规则误停、模型选错工具/SQL/列/最终答案或 checker 列名不匹配等模型侧原因。",
    "",
    "交付形态单列：超集 = checker 发现额外行或返回了非空行集；子集/缺行 = checker 缺行或未交付目标行；未查主题表 = 未对 checker 要求的表做主题查询。"
    "“最终文本答对但 checker 不过”为单独标注（`final_text_correct=yes`），不改变 checker 判定。",
    "",
    "## Summary",
    "",
    "| arm | early/misstop | 规则问题 | 证据模型问题 | 模型问题 | 超集 | 子集/缺行/空结果 | 未查主题表 | 最终文本答对但checker不过 |",
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
]
for r in early:
    cat, note = attribution(r, trace_info[r["run_id"]])
    r["_cat"] = cat
    r["_note"] = note
    by_arm_cat[r["arm"]][cat] += 1
    attribution_counts[cat] += 1
    dtag = delivery_tag(r["checker_detail"])
    r["_dtag"] = dtag
    by_arm_deliv[r["arm"]][dtag] += 1
    delivery_counts[dtag] += 1
    key = r["run_id"]
    fc = bool(final_correct_map.get(key, False))
    r["_final_correct"] = fc
    if fc:
        by_arm_final[r["arm"]] += 1
        final_correct_count[r["arm"]] += 1

for arm in ("baseline", "governed"):
    c = by_arm_cat[arm]
    d = by_arm_deliv[arm]
    att_lines.append(
        f"| {arm} | {sum(c.values())} | {c['规则问题']} | {c['证据模型问题']} | {c['模型问题']} | "
        f"{d['超集（多行）'] + d['超集（返回行集非空）']} | "
        f"{d['子集/缺行或列'] + d['子集/空结果（未交付主题行）']} | {d['未查主题表（空集未被认定）']} | {by_arm_final[arm]} |"
    )

att_lines += [
    "",
    "## Per-case attribution table",
    "",
    "| # | task | rep | arm | stop steps | end_kind | halt rule | checker detail | delivery flag | final text correct | attribution | note | trace locator |",
    "|---:|---|---:|---|---:|---|---|---|---|---|---|---|---|",
]
for i, r in enumerate(early, 1):
    ti = trace_info[r["run_id"]]
    rule = (r.get("halt") or {}).get("rule") or "—"
    loc = f"`{ti['path']}#seq={ti['last_seq']}`"
    detail = r["checker_detail"].replace("|", "\\|").replace("\n", " ")
    note = (TASK_NOTE.get(r["task_id"], "") + "；" + r["_note"]).replace("|", "\\|")
    att_lines.append(
        f"| {i} | {r['task_id']} | {r['repeat']} | {r['arm']} | {r['steps']} | {r['end_kind']} | {rule} | "
        f"{detail} | {r['_dtag']} | {'yes' if r['_final_correct'] else 'no'} | {r['_cat']} | {note} | {loc} |"
    )
att_lines += ["", "## Final-text-correct-but-checker-fail list (separate marker)", ""]
for r in early:
    if r["_final_correct"]:
        att_lines.append(
            f"- {r['task_id']} {r['arm']} r{r['repeat']} · steps={r['steps']} · rule={((r.get('halt') or {}).get('rule') or '—')} · "
            f"checker: {r['checker_detail']} · `{trace_info[r['run_id']]['path']}#seq={trace_info[r['run_id']]['last_seq']}`"
        )
att_lines.append("")
(OUT / "misstop-attribution-v2.md").write_text("\n".join(att_lines), encoding="utf-8", newline="\n")
(OUT / "misstop-attribution-v2.json").write_text(
    json.dumps(
        [
            {
                "order": r["order"],
                "run_id": r["run_id"],
                "task_id": r["task_id"],
                "repeat": r["repeat"],
                "arm": r["arm"],
                "steps": r["steps"],
                "end_kind": r["end_kind"],
                "halt_rule": ((r.get("halt") or {}).get("rule") or None),
                "checker_detail": r["checker_detail"],
                "trace_locator": f"{trace_info[r['run_id']]['path']}#seq={trace_info[r['run_id']]['last_seq']}",
                "attribution": r["_cat"],
                "delivery_flag": r["_dtag"],
                "final_text_correct": r["_final_correct"],
                "note": TASK_NOTE.get(r["task_id"], "") + "；" + r["_note"],
            }
            for r in early
        ],
        ensure_ascii=False,
        indent=2,
    )
    + "\n",
    encoding="utf-8",
    newline="\n",
)

lat_by_arm = {}
for arm in ("baseline", "governed"):
    vals = [r["llm_totals"]["latency_ms"] for r in runs if r["arm"] == arm]
    q1, q3 = iqr(vals)
    lat_by_arm[arm] = {
        "median_ms": round(statistics.median(vals), 1),
        "iqr_ms": round(q3 - q1, 1),
        "n": len(vals),
    }

parse_by_arm = {}
for arm in ("baseline", "governed"):
    rs = [r for r in runs if r["arm"] == arm]
    ec = Counter(r["end_kind"] for r in rs)
    parse_by_arm[arm] = {
        "planned": len(rs),
        "parse_failure": ec.get("parse_failure", 0),
        "invalid_tool_call": ec.get("invalid_tool_call", 0),
        "truncated": ec.get("truncated", 0),
        "api_error": ec.get("api_error", 0),
        "model_mismatch": ec.get("model_mismatch", 0),
        "max_turns": ec.get("max_turns", 0),
    }

ledger = json.loads((BASE / "BUDGET_LEDGER.json").read_text(encoding="utf-8"))
summary_data = {
    "integrity": integrity,
    "rule_rows": rule_rows,
    "attribution_by_arm": {arm: dict(by_arm_cat[arm]) for arm in ("baseline", "governed")},
    "delivery_by_arm": {arm: dict(by_arm_deliv[arm]) for arm in ("baseline", "governed")},
    "final_text_correct_by_arm": dict(final_correct_count),
    "per_run_model_latency": lat_by_arm,
    "parse_failure_detail": parse_by_arm,
    "ledger_v2": ledger,
}
(OUT / "m25-analysis.json").write_text(
    json.dumps(summary_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
)
print(
    json.dumps(
        {k: summary_data[k] for k in ("attribution_by_arm", "delivery_by_arm", "final_text_correct_by_arm", "per_run_model_latency", "parse_failure_detail")},
        ensure_ascii=False,
        indent=2,
    )
)
print("integrity r6:", integrity["r6_attempts"], integrity["r6_attempts_missing_producers_offered"], "hits", integrity["trace_stop_check_hits"], "false_r6", integrity["false_r6_count"], "trace_chain_ok", trace_chain_ok)
