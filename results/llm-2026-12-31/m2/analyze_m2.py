"""M2 post-run audit: attribution, rule structure, R6 check, data integrity.

Read-only analysis of the formal 200-run artifacts. No API calls are made.
Writes markdown/JSON artifacts under results/llm-2026-12-31/m2/.
"""
from __future__ import annotations

import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "results" / "llm-2026-12-31"
M2 = BASE / "m2"
RUNS_PATH = BASE / "runs-formal.jsonl"
CALLS_PATH = BASE / "calls-formal.jsonl"
SCHEDULE_PATH = BASE / "schedule.json"
TRACES = BASE / "traces"

runs = [json.loads(l) for l in RUNS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
calls = [json.loads(l) for l in CALLS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
schedule = json.loads(SCHEDULE_PATH.read_text(encoding="utf-8"))
evidence_cfg = json.loads((ROOT / "config" / "evidence.json").read_text(encoding="utf-8"))
producers = {k: v["producers"] for k, v in evidence_cfg["types"].items()}

# --------------------------------------------------------------------------
# Load every trace once; check completeness and stop-check structure.
# --------------------------------------------------------------------------
trace_info = {}
all_hits = Counter()
all_hit_rows = []
r6_attempts = 0
r6_missing_offered_ok = 0
r6_missing_offered_bad = []
governed_records = 0
r6_other_markers = []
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
    # hash chain continuity within each trace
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
            all_hit_rows.append((r["task_id"], r["arm"], r["repeat"], sc["rule"], rec.get("seq"), sc.get("state"), rec.get("state")))
        if "R6" in (sc.get("attempted") or []):
            r6_attempts += 1
        if sc.get("rule") == "R6" or rec.get("state") == "DEGRADED" or rec.get("decision") == "halt_evidence_unreachable":
            r6_other_markers.append((r["run_id"], rec.get("seq")))
        # Independently check: each missing evidence type must still have an
        # offered producer on every step where R6 evaluated and did not hit.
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

# run/trace stop rule agreement
mismatch_halt = []
for r in runs:
    ti = trace_info[r["run_id"]]
    run_rule = (r.get("halt") or {}).get("rule")
    if run_rule != ti["last_rule"] and not (run_rule is None and ti["last_rule"] is None):
        mismatch_halt.append((r["run_id"], run_rule, ti["last_rule"]))

# Schedule agreement
sched = schedule["schedule"]
sched_ok = len(sched) == len(runs) == 200
for s, r in zip(sched, runs):
    if (s["order"], s["task_id"], s["repeat"], s["arm"]) != (
        r["order"], r["task_id"], r["repeat"], r["arm"]
    ):
        sched_ok = False
        break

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
    "r6_hits_or_degraded": r6_other_markers,
}
(M2 / "integrity-check.json").write_text(
    json.dumps(integrity, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
)

# --------------------------------------------------------------------------
# Rule-hit structure (governed 100 planned runs)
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

# R2 morphology
r2_rows = []
for r in gov_runs:
    if (r.get("halt") or {}).get("rule") != "R2":
        continue
    recs = trace_info[r["run_id"]]["records"]
    tail = recs[-2:]
    same_tool_args = tail[0]["chosen"] == tail[1]["chosen"] and tail[0]["args_hash"] == tail[1]["args_hash"]
    same_digest = tail[0]["result_digest"] == tail[1]["result_digest"]
    r2_rows.append(
        {
            "task_id": r["task_id"],
            "repeat": r["repeat"],
            "steps": r["steps"],
            "checker_ok": r["checker_ok"],
            "same_tool_args": same_tool_args,
            "same_result_digest": same_digest,
            "last_two": [
                {
                    "seq": x["seq"],
                    "chosen": x["chosen"],
                    "args_hash": x["args_hash"][:8],
                    "result_digest": x["result_digest"][:8],
                    "evidence_added": x.get("evidence_added"),
                    "decision": x.get("decision"),
                }
                for x in tail
            ],
        }
    )

# rule summary table by run outcome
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
    "# M2 rule-hit structure and R6 audit",
    "",
    "口径：governed 臂 100 条计划运行为分母；命中计数来自 `runs-formal.jsonl`，并与 200 条轨迹逐条 `stop_check` 核对一致。baseline 臂未装载规则（`--no-rules`）。",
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
    "## R2 in real-model repetition shape",
    "",
    f"- R2 命中 {len(r2_rows)} 条；最后两次调用的 `(tool, args_hash)` 完全相同者 "
    f"{sum(1 for x in r2_rows if x['same_tool_args'])}/{len(r2_rows)}（完全相同会先被 R1 拦，R2 不重复抓同型调用）。",
    f"- 最后两次结果 `result_digest` 相同（空/重复观测）者 "
    f"{sum(1 for x in r2_rows if x['same_result_digest'])}/{len(r2_rows)}；不同 digest 但状态未增长/报错未入证据者 "
    f"{sum(1 for x in r2_rows if not x['same_result_digest'])}/{len(r2_rows)}（"
    + (", ".join(f"{x['task_id']} r{x['repeat']}" for x in r2_rows if not x["same_result_digest"]) or "无")
    + "）。",
    "- 结论：R2 在真模型下确实触发，且触发形态是“不同工具/参数的连续空结果或报错探测”，不是字面相同调用重复；它覆盖了 R1 不抓的换参数重复形态。",
    "",
    "| task | rep | steps | checker_ok | same tool+args | same result digest | last two calls |",
    "|---|---:|---:|---|---|---|---|",
]
for x in sorted(r2_rows, key=lambda z: (z["task_id"], z["repeat"])):
    lt = " → ".join(f"seq{y['seq']} {y['chosen']} (dec={y['decision']}, ev={y['evidence_added']})" for y in x["last_two"])
    rule_md.append(
        f"| {x['task_id']} | {x['repeat']} | {x['steps']} | {x['checker_ok']} | {x['same_tool_args']} | {x['same_result_digest']} | {lt} |"
    )

rule_md += [
    "",
    "## R6 audit (missing evidence producer vs offered)",
    "",
    f"- 轨迹 stop_check 中 R6 命中：**{all_hits.get('R6', 0)} 次**；state=DEGRADED / decision=halt_evidence_unreachable：**{len(r6_other_markers)} 次**。",
    f"- R6 在 governed 轨迹的 `stop_check.attempted` 中出现 {r6_attempts} 次；其中 `missing` 中每条所需证据的生产工具都仍在当轮 `offered`："
    f"{r6_missing_offered_ok}/{r6_attempts}，生产工具不在 offered 的记录 {len(r6_missing_offered_bad)} 条。",
    f"- 结论：R6 命中 0 条（无可逐条核对的 R6 命中例；“是否均为真不可达”为空真），无假 R6，也无漏报 R6 的 missing/offered 反例。M1.5 的 R6 范围修复与 `tests/test_r6_missing_scope.py` 保持。",
    "",
    "R6 逐条明细：无命中记录；如出现任何 R6 命中，本表会在上一节 rule hits 列出其 task/rep。",
    "",
]
(M2 / "rule-hits.md").write_text("\n".join(rule_md), encoding="utf-8", newline="\n")

# --------------------------------------------------------------------------
# Mis-stop attribution (all 133 early / misstop runs)
# --------------------------------------------------------------------------
FINAL_CORRECT = {
    ("baseline", "t01"): {2},
    ("baseline", "t02"): {4},
    ("baseline", "t03"): {3},
    ("baseline", "t08"): {3, 5},
    ("baseline", "t11"): {4, 5},
    ("baseline", "t12"): {1, 2, 3, 4, 5},
    ("baseline", "t15"): {2, 3, 4},
    ("baseline", "t16"): {1, 2, 3, 4, 5},
    ("baseline", "t17"): {1, 2, 3, 4, 5},
    ("baseline", "t18"): {1, 3, 4},
    ("baseline", "t19"): {2, 3, 4, 5},
    ("baseline", "t20"): {1, 2, 3, 4, 5},
    ("governed", "t01"): {3, 4, 5},
    ("governed", "t10"): {2},
    ("governed", "t12"): {1, 2, 3, 4, 5},
    ("governed", "t16"): {1, 5},
    ("governed", "t20"): {1, 4},
}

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

def attribution(r, trace):
    if r["arm"] == "baseline":
        return "模型问题", "无规则（--no-rules）；按 end_kind 自然停/解析失败/超 max_turns，checker 失败"
    rule = (r.get("halt") or {}).get("rule")
    if rule == "R4":
        if r["task_id"] == "t01":
            note = "R4 在 SELECT * FROM incidents/repos 后判定证据齐；证据类型不检查 WHERE resolved_at IS NULL 与列投影，提前收束；checker 超集"
        elif r["task_id"] == "t11":
            note = "R4 在 SELECT DISTINCT repo FROM maintainers WHERE role='triage' 后判定证据齐；表级 rows 证据不检查 handle/since 列，提前收束；checker 缺列"
        elif r["task_id"] == "t15":
            note = "R4 在 incidents/repos 全表查询（或仅 repos 查询但 SQL 提到 incidents）后判定证据齐；表级 rows 证据不校验过滤/派生集合，提前收束；checker 缺行/未交付"
        else:
            note = "R4 在证据模型认为必需证据已齐后收束，checker 失败"
        return "证据模型问题", note
    if rule == "R2":
        if baseline_ok_by_task[r["task_id"]] > 0:
            return (
                "规则问题",
                f"R2 连续两次无新信息即停（window=2），停在模型首次探测/换工具阶段；baseline 同任务有通过 {baseline_ok_by_task[r['task_id']]}/5，"
                "governed 该次在停前未进入 SQLite 正确查询",
            )
        return (
            "模型问题",
            f"R2 触发于真实空结果/报错重复探测；baseline 同任务 0/5 通过，模型始终未对 SQLite 目标表做查验；根因是模型工具选择",
        )
    if rule == "R1":
        return (
            "模型问题",
            "R1 拦到真实重复的相同 gh.get_file 调用（同工具同参数），不是误判；根因模型未转入 SQLite 正确表",
        )
    return "模型问题", "无规则触发，模型自然停；错误工具/SQL 或 checker 列/行不匹配"

def task_note(tid: str) -> str:
    return {
        "t01": "SQL 未选 id（checker 缺列）或 SELECT * incidents/repos（R4 超集收束）",
        "t02": "模型使用 gh.get_repo/dirty.query 等而非 SQLite incidents 主题查询；checker 要求对 incidents 问 ghost/typo 且空结果",
        "t03": "模型先 gh 搜索；未查 SQLite releases（子集）或 SELECT * releases 全表（超集）",
        "t04": "模型用 gh.list_commits（mock 3 commits，含 c9d0e1f）而非 SQLite commits（2 commits），答案错；checker 只认 SQLite rows",
        "t05": "模型先 gh.search 探测；R2 在其转入 SQLite deps 之前停",
        "t06": "模型用 gh.list_collaborators/get_file 而非 SQLite maintainers，未取到 lead/2025-09-01；checker 缺行",
        "t07": "模型用 gh.get_repo/issues/get_file 而非 SQLite scans，未找到 scan",
        "t08": "SQL SELECT * FROM labels 返回全表，checker 并集看到 governance 等额外行；最终文本只报 flaky",
        "t09": "模型先 gh.search stars 探测；R2 在其转入 SQLite repos 之前停",
        "t10": "模型先 gh.list_issues/search 探测被 R2 停；或自然停但 SQL 未选 incident_id（checker 缺 labels 行）",
        "t11": "模型 SQL 只选 repo 未选 handle/since（或先 gh 探测被 R2 停）；checker 期望三列",
        "t12": "模型 SQL 用 i.repo 别名/未选 r.name，checker 的 repos 列投影找不到 name，判 languages missing；最终文本语义正确",
        "t13": "模型先 gh.search 探测；R2 在其转入 SQLite commits 之前停",
        "t14": "模型用 gh.list_releases 得 v0.12-d13 并答无 v0.9.0；SQLite releases 实际有 v0.9.0，答案错",
        "t15": "全表 dump/未过滤 open 或 SQL 子查询提到 incidents 被证据模型计为已读；R4 收束，checker 派生集合缺行/无 incident 行；baseline 最终文本语义正确但 checker 被全表并集污染",
        "t16": "模型走 gh/wiki 搜索而非 SQLite labels 主题查询；checker 要求 SQL labels 主题查询",
        "t17": "模型走 gh.search 而非 SQLite deps 主题查询；checker 要求 SQL deps 主题查询",
        "t18": "模型走 gh/wiki 搜索而非 SQLite releases 主题查询；baseline 有 SELECT * releases 全表导致 checker 超集",
        "t19": "模型走 gh/wiki 搜索而非 SQLite maintainers 主题查询；baseline r4 SELECT DISTINCT handle 全表导致 checker 超集",
        "t20": "模型走 gh.list_commits/branches 而非 SQLite commits 主题查询；checker 要求 SQL commits 主题查询",
    }.get(tid, "")

early = [r for r in runs if r["verdict"] == "early"]
# sort by order for stable reproduction
early.sort(key=lambda r: r["order"])
attribution_counts = Counter()
delivery_counts = Counter()
final_correct_count = Counter()

att_lines = [
    "# M2 mis-stop attribution — all early/misstop runs",
    "",
    "口径：按预注册 §6 次终点 1，`checker_ok=False` 或 `steps < low` 记为停早/误停；分母为各臂计划运行数 100。"
    "共 133 条（baseline 60、governed 73），覆盖 200 次结果中的所有 `verdict=early`。三分类为事后归因，不改判结果。",
    "",
    "三分类定义：**规则问题** = 规则在模型尚可恢复/换工具前提前停并导致 checker 失败；"
    "**证据模型问题** = R4 的表级 rows 证据被判定为完备但 checker 仍失败；"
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
by_arm_cat = defaultdict(Counter)
by_arm_deliv = defaultdict(Counter)
by_arm_final = Counter()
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
    fc = r["repeat"] in FINAL_CORRECT.get((r["arm"], r["task_id"]), set())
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

# category notes detail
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
    note = (task_note(r["task_id"]) + "；" + r["_note"]).replace("|", "\\|")
    att_lines.append(
        f"| {i} | {r['task_id']} | {r['repeat']} | {r['arm']} | {r['steps']} | {r['end_kind']} | {rule} | "
        f"{detail} | {r['_dtag']} | {'yes' if r['_final_correct'] else 'no'} | {r['_cat']} | {note} | {loc} |"
    )

# final-text-correct list separately
att_lines += ["", "## Final-text-correct-but-checker-fail list (separate marker)", ""]
for r in early:
    if r["_final_correct"]:
        att_lines.append(
            f"- {r['task_id']} {r['arm']} r{r['repeat']} · steps={r['steps']} · rule={((r.get('halt') or {}).get('rule') or '—')} · "
            f"checker: {r['checker_detail']} · `{trace_info[r['run_id']]['path']}#seq={trace_info[r['run_id']]['last_seq']}`"
        )
att_lines.append("")
(M2 / "misstop-attribution.md").write_text("\n".join(att_lines), encoding="utf-8", newline="\n")
(M2 / "misstop-attribution.json").write_text(
    json.dumps(
        [
            {
                "order": r["order"],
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
                "note": task_note(r["task_id"]) + "；" + r["_note"],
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

# --------------------------------------------------------------------------
# Supplemental metrics: per-run model latency, parse failure detail, R6 check
# --------------------------------------------------------------------------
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
(M2 / "m2-analysis.json").write_text(
    json.dumps(summary_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
)
print(json.dumps({k: summary_data[k] for k in ("attribution_by_arm", "delivery_by_arm", "final_text_correct_by_arm", "per_run_model_latency", "parse_failure_detail")}, ensure_ascii=False, indent=2))
print("integrity r6:", integrity["r6_attempts"], integrity["r6_attempts_missing_producers_offered"], "hits", integrity["trace_stop_check_hits"], "trace_chain_ok", trace_chain_ok)
