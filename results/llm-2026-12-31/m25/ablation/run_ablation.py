"""M2 deterministic leave-one-rule-out ablation (zero LLM cost).

Runs the same deterministic policies as scripts/experiment.py for each of the
five rule exclusions, plus a same-harness all-rules control. The upstream is
local; no DeepSeek API is contacted.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp import StdioServerParameters  # noqa: E402

import agent.loop as agent_loop  # noqa: E402
from agent import load_tasks  # noqa: E402
from gateway.metrics import TaskResult, summarise  # noqa: E402
from tasks.checkers import answers_from_turns, check  # noqa: E402

HERE = Path(__file__).resolve().parent
WRAPPER = HERE / "gateway_ablation.py"
TRACE_DIR = HERE / "traces"
OUT_JSONL = HERE / "ablation-runs.jsonl"
OUT_MD = HERE / "ablation-table.md"
VARIANTS = [
    ("full_control", None),
    ("without_R1", "R1"),
    ("without_R2", "R2"),
    ("without_R3", "R3"),
    ("without_R4", "R4"),
    ("without_R6", "R6"),
]


def run_one(task, variant: str, exclude: str | None):
    run_id = f"ablation-{variant}-{task.id}-{uuid.uuid4().hex[:6]}"
    original = agent_loop.gateway_params

    def params(extra):
        args = [str(WRAPPER)]
        if exclude:
            args += ["--exclude-rule", exclude]
        args += list(extra)
        return StdioServerParameters(
            command=sys.executable,
            args=args,
            cwd=str(ROOT),
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )

    agent_loop.gateway_params = params
    try:
        result = agent_loop.run_task_sync(
            task, run_id=run_id, trace_dir=TRACE_DIR
        )
    finally:
        agent_loop.gateway_params = original
    verdict = check(task.id, answers_from_turns(result.turns))
    halt = dict(result.halt or {})
    return {
        "variant": variant,
        "exclude": exclude,
        "task_id": task.id,
        "adversarial": not task.required_evidence,
        "optimal": int(task.optimal_steps or 0),
        "steps": result.steps,
        "checker_ok": verdict.ok,
        "checker_detail": verdict.detail,
        "end_kind": result.stop_reason,
        "rule": str(halt.get("rule", "-")),
        "state": str(halt.get("state", "-")),
        "trace_path": str(Path(result.trace_path).relative_to(ROOT)),
    }


def run_variant(args):
    variant, exclude = args
    tasks = load_tasks()
    out = []
    for task in tasks:
        rec = run_one(task, variant, exclude)
        out.append(rec)
        print(
            f"[{variant}] {rec['task_id']} steps={rec['steps']} rule={rec['rule']} "
            f"state={rec['state']} answer={'ok' if rec['checker_ok'] else 'WRONG'}",
            flush=True,
        )
    return out


def main() -> int:
    from concurrent.futures import ProcessPoolExecutor

    TRACE_DIR.mkdir(parents=True, exist_ok=True)
    tasks = load_tasks()
    records = []
    with ProcessPoolExecutor(max_workers=min(6, len(VARIANTS))) as pool:
        for part in pool.map(run_variant, VARIANTS):
            records.extend(part)
    # Preserve canonical variant/task order for deterministic output.
    order = {v: i for i, (v, _) in enumerate(VARIANTS)}
    task_order = {t.id: i for i, t in enumerate(tasks)}
    records.sort(key=lambda r: (order[r["variant"]], task_order[r["task_id"]]))
    OUT_JSONL.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    lines = [
        "# Deterministic leave-one-rule-out ablation (zero LLM cost)",
        "",
        "旧口径（不与真 LLM 结果混写）：自制 20 任务、确定性策略 Agent、无 LLM、本地 MCP upstream。",
        "每条规则关闭时仅跑 governed 侧 20 任务；checker 与 `scripts/experiment.py` 相同。",
        "",
        "| variant | omitted | right | early | late | calls | mean steps | halt rules |",
        "|---|---|---|---|---|---|---|---|",
    ]
    summaries = []
    for variant, exclude in VARIANTS:
        rs = [r for r in records if r["variant"] == variant]
        rows = [
            TaskResult(
                task_id=r["task_id"],
                adversarial=r["adversarial"],
                optimal=r["optimal"],
                baseline_steps=r["steps"],
                baseline_answer=r["checker_ok"],
                baseline_end=r["end_kind"],
                governed_steps=r["steps"],
                governed_answer=r["checker_ok"],
                governed_end=r["end_kind"],
                governed_rule=r["rule"],
                governed_state=r["state"],
            )
            for r in rs
        ]
        s = summarise(rows, run="governed")
        rules = {}
        for r in rs:
            rules[r["rule"]] = rules.get(r["rule"], 0) + 1
        rule_txt = ", ".join(f"{k}={v}" for k, v in sorted(rules.items()))
        lines.append(
            f"| {variant} | {exclude or '—'} | {s.right}/{s.total} | {s.early}/{s.total} | "
            f"{s.late}/{s.total} | {s.calls} | {s.calls / s.total:.2f} | {rule_txt} |"
        )
        summaries.append(
            {
                "variant": variant,
                "exclude": exclude,
                "right": s.right,
                "early": s.early,
                "late": s.late,
                "total": s.total,
                "calls": s.calls,
                "rules": rules,
            }
        )

    lines += ["", "## Per-task detail (steps / checker / rule)", "", "| task | " + " | ".join(v for v, _ in VARIANTS) + " |", "|---|" + "---|" * len(VARIANTS)]
    for task in tasks:
        cells = []
        for variant, _ in VARIANTS:
            r = next(x for x in records if x["variant"] == variant and x["task_id"] == task.id)
            cells.append(
                f"{r['steps']}/{'ok' if r['checker_ok'] else 'FAIL'}/{r['rule']}"
            )
        lines.append(f"| {task.id} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "注：`full_control` 为同一 ablation harness 下全开五规则复跑，应与 `results/table.md` 的 governed 列逐项一致；`results/table.md` 的 baseline 旧口径为 182 次调用、0/20 停对、20/20 停晚、0/20 误停。",
        "",
    ]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    (HERE / "ablation-summary.json").write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote {OUT_JSONL} and {OUT_MD}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
