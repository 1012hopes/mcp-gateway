"""Offline ablation launcher: gateway with one stop rule omitted.

Used only by the M2 deterministic leave-one-rule-out experiment. It does not
change rule semantics or any gateway source file; it monkeypatches the rule
assembly point in-process so a deterministic 20-task run can omit exactly one
of R1/R2/R3/R4/R6.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway import __main__ as gm  # noqa: E402
from gateway.rules import (  # noqa: E402
    BudgetExhausted,
    DuplicateCall,
    EvidenceComplete,
    EvidenceUnreachable,
    NoProgress,
)
from gateway.stop import StopController  # noqa: E402

argv = list(sys.argv[1:])
exclude = None
if "--exclude-rule" in argv:
    idx = argv.index("--exclude-rule")
    exclude = argv[idx + 1]
    del argv[idx : idx + 2]
if exclude not in (None, "R1", "R2", "R3", "R4", "R6"):
    print(f"invalid --exclude-rule: {exclude!r}", file=sys.stderr, flush=True)
    raise SystemExit(2)


def build_controller(evidence, *, enabled=True):
    if not enabled:
        return StopController(())
    rules = [
        ("R1", lambda: DuplicateCall()),
        ("R4", lambda: EvidenceComplete()),
        ("R6", lambda: EvidenceUnreachable(evidence)),
        ("R2", lambda: NoProgress()),
        ("R3", lambda: BudgetExhausted()),
    ]
    return StopController(tuple(factory() for name, factory in rules if name != exclude))


gm.build_controller = build_controller

if __name__ == "__main__":
    raise SystemExit(gm.main(argv))
