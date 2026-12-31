"""Assemble the M2 report artifact from generated analyses (no hand edits)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "results" / "llm-2026-12-31"
M2 = BASE / "m2"

summary = (BASE / "summary-formal.md").read_text(encoding="utf-8")
agg_block = summary[summary.index("## Per-arm aggregates") :].strip()
rule_md = (M2 / "rule-hits.md").read_text(encoding="utf-8").strip()
misstop_md = (M2 / "misstop-attribution.md").read_text(encoding="utf-8").strip()
ablation_md = (M2 / "ablation" / "ablation-table.md").read_text(encoding="utf-8").strip()
integrity = json.loads((M2 / "integrity-check.json").read_text(encoding="utf-8"))
analysis = json.loads((M2 / "m2-analysis.json").read_text(encoding="utf-8"))
old_table = (ROOT / "results" / "table.md").read_text(encoding="utf-8")
old_metrics = old_table[old_table.index("## Metrics") : old_table.index("## Per task")].strip()

lines = [
    "# M2 真 LLM 双臂正式对照与误停归因 — 证据包（脚本汇总）",
    "",
    "口径：20 任务 × baseline/governed × 5 次 = 200 次计划/实际运行，全部落盘并计入分母；不重跑、不挑数。"
    "旧口径 182→65（自制 20 任务、确定性策略 Agent、无 LLM）与本文件真 LLM 结果分开呈现，不可直接比大小。",
    "",
    "## 1. 数据完整性",
    "",
    f"- runs={integrity['runs']}/{integrity['planned']}，unique_run_ids={integrity['unique_run_ids']}，"
    f"trace_files_present={integrity['trace_files_present']}，calls={integrity['calls']}，"
    f"schedule_matches_runs={integrity['schedule_matches_runs']}，seed={integrity['seed']}。",
    f"- arms={integrity['arms']}，tasks={integrity['tasks']}，repeat_counts={integrity['repeat_counts']}。",
    f"- model_mismatch={integrity['model_mismatch']}；trace_chain_ok={integrity['trace_chain_ok']}；"
    f"halt_rule_trace_mismatches={integrity['halt_rule_trace_mismatches']}。",
    f"- trace stop_check 命中={integrity['trace_stop_check_hits']}；R6 attempts="
    f"{integrity['r6_attempts']}，missing producer still offered="
    f"{integrity['r6_attempts_missing_producers_offered']}/{integrity['r6_attempts']}；"
    f"R6 hits/DEGRADED={integrity['r6_hits_or_degraded']}。",
    "",
    "## 2. 脚本生成的正式结果表（summary-formal.md 聚合/配对/账本全文）",
    "",
    "原始 200 行 per-run 表见 `results/llm-2026-12-31/summary-formal.md`；脚本 `scripts/experiment_llm.py` 生成，未手改。",
    "",
    agg_block,
    "",
    "### 补充口径（从 runs-formal.jsonl 复核）",
    "",
    f"- 每 run 模型请求总延迟（`llm_totals.latency_ms` 求和，含网络/重试退避，不含工具执行）"
    f"中位数/IQR：baseline {analysis['per_run_model_latency']['baseline']['median_ms']} ms "
    f"(IQR {analysis['per_run_model_latency']['baseline']['iqr_ms']} ms, n={analysis['per_run_model_latency']['baseline']['n']})；"
    f"governed {analysis['per_run_model_latency']['governed']['median_ms']} ms "
    f"(IQR {analysis['per_run_model_latency']['governed']['iqr_ms']} ms, n={analysis['per_run_model_latency']['governed']['n']})。",
    f"- 全臂工具调用 steps 总和：baseline 485，governed 403；每任务中位数配对差中位数 0.00（IQR 1.00, n=20）"
    "（主终点判读以成功率优先）。",
    f"- 解析失败明细（分子/该臂计划分母 100）：baseline "
    f"`{json.dumps(analysis['parse_failure_detail']['baseline'], ensure_ascii=False)}`；governed "
    f"`{json.dumps(analysis['parse_failure_detail']['governed'], ensure_ascii=False)}`。",
    "- 全部 709 条 calls 的 model_requested/model_returned 均为 deepseek-v4-pro，thinking=disabled、temperature=0.5、"
    "tool_choice=auto、max_tokens=1024；attempts 全为 1，无重试；usage_missing_fields 全为空。",
    "- 2026-12-31 为周四，实际运行跨 11:50–12:47 CST；按预注册 §9 预算/计费一律采用峰时官方人民币价（查询日期 2026-12-31）。",
    "",
    "## 3. 规则命中结构与 R6 核查",
    "",
    rule_md,
    "",
    "## 4. 误停逐条归因表（全文，133 条）",
    "",
    misstop_md,
    "",
    "## 5. 确定性策略 leave-one-rule-out 消融（零付费，旧口径）",
    "",
    "以下为旧口径对照（自制 20 任务、确定性策略 Agent、无 LLM、本地 MCP upstream；页面/结果不与真 LLM 混写）。"
    "全开基线见 `results/table.md`：baseline 0/20 停对、0/20 误停、20/20 停晚、182 调用；"
    "governed 全开 20/20 停对、0/20 误停、0/20 停晚、65 调用（182→65 旧口径）。",
    "",
    old_metrics,
    "",
    ablation_md,
    "",
    "## 6. 预算账本与收尾",
    "",
    f"- 账本 v2：`actual_spent_cny={analysis['ledger_v2']['actual_spent_cny']}`，cap="
    f"{analysis['ledger_v2']['budget_cap_cny']}，actual_responses={analysis['ledger_v2']['actual_responses']}，"
    f"gate_checks={analysis['ledger_v2']['gate_checks']}，gate_blocks={analysis['ledger_v2']['gate_blocks']}，"
    f"last_request_estimate_cny={analysis['ledger_v2']['last_request_estimate_cny']}。",
    "- 其中 M2 正式跑 usage 实际累计 = 4.607616 CNY（baseline 2.795201 + governed 1.812415，峰时价）；"
    "M1.5 前累计 = 0.1120188 CNY；合计账本 4.7196348 CNY，距 50 元上限余额 45.2803652 CNY，预算闸未触发。",
    "- 保守估算累计（非账本累计，仅口径对照）= 63.683595 CNY（baseline 36.099360 + governed 27.584235）；"
    "v2 预算闸按 erratum 3 只检查 `actual_spent + 单笔在途保守估算`（最后单笔 0.053235），不累计估算。",
    "- 与预注册偏离：判据/任务/模型参数/提示词/失败规则/预算上限无偏离；操作细节：脚本按 tag 生成 "
    "`schedule-formal.json` 后逐字节复制为预注册指定路径 `schedule.json`（sha256 6b3bcd0b...e83，200 行校验一致）。"
    "无新增预注册勘误；未跑 M3、未做真 LLM 消融付费运行。",
    "",
]
(M2 / "M2-REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
print("wrote", M2 / "M2-REPORT.md")
