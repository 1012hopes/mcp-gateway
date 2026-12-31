"""Dump all v2 early/checker-fail runs for manual final-text review (read-only)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "results" / "llm-2026-12-31"
OUT = BASE / "m25" / "v2" / "failures-for-review-v2.md"
runs = [json.loads(l) for l in (BASE / "runs-formal-v2.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
early = sorted([r for r in runs if r["verdict"] == "early"], key=lambda r: (r["arm"], r["task_id"], r["repeat"]))
lines = [
    "# v2 early/checker-fail runs for manual final-text review",
    "",
    f"Total {len(early)} (baseline {sum(1 for r in early if r['arm']=='baseline')}, governed {sum(1 for r in early if r['arm']=='governed')}).",
    "For each run, record whether final_content semantically matches the task's correct answer in `final-text-correct-v2.json` (key=run_id, value=true) ONLY when checker failed but final text answers correctly; do not change checker verdicts.",
    "",
]
for i, r in enumerate(early, 1):
    halt = (r.get("halt") or {}).get("rule") or "—"
    lines += [
        f"## {i}. {r['run_id']} | {r['task_id']} {r['arm']} r{r['repeat']} | steps={r['steps']} | end={r['end_kind']} | halt={halt} | verdict={r['verdict']}",
        "",
        f"- checker_detail: {r['checker_detail']}",
        f"- trace: {r['trace_path']}",
        f"- tool_actions: `{json.dumps(r['tool_actions'], ensure_ascii=False)}`",
        "",
        "```text",
        (r.get("final_content") or "(none)")[:4000],
        "```",
        "",
    ]
OUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
print(OUT, len(early))
