"""Plain-text review packet: the actuary's term queue, the settlement and the statement check."""

from __future__ import annotations

from typing import Any

from .settle import STEP_NAMES, STEPS, fmt
from .terms import TERMS


def render(case: dict[str, Any], out: dict[str, Any]) -> str:
    L = [f"Contract {case['id']}  ({out['setup']})", "", "TERMS FOR ACTUARY APPROVAL"]
    for k, spec in TERMS.items():
        ev = out["evidence"][k]
        v = out["terms"][k]
        L.append(f"  [{ev['status'].upper():5}] {spec['label']}: {v}   (Section {ev['section'] or '?'})")
        if ev["quote"]:
            L.append(f'          "{ev["quote"][:160]}"')
        for f in ev["flags"]:
            L.append(f"          check: {f}")
    for k, n in (out.get("notes") or {}).items():
        L.append(f"  note on {k}: {n}")
    L += ["", "SETTLEMENT (contract terms vs plan statement)"]
    if out["lines"]:
        for s in STEPS:
            mark = " <- first difference" if s == out["reconciliation"]["step"] else ""
            L.append(f"  {STEP_NAMES[s]:<40} {fmt(s, out['lines'][s]):>18}  {fmt(s, case['statement'][s]):>18}{mark}")
    L += ["", f"STATEMENT: {out['reconciliation']['status'].upper()}", "  " + out["reconciliation"]["explanation"]]
    return "\n".join(L) + "\n"
