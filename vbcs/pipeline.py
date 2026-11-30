"""One contract end to end: extract terms, guardrails, settle, reconcile with the plan's statement."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import agent, rules
from .settle import reconcile, settle
from .terms import TERMS, complete, finalize

SETUPS = ["rules", "claude"]


def load(folder: Path) -> dict[str, Any]:
    return {
        "id": folder.name,
        "contract": (folder / "contract.md").read_text(),
        "performance": json.loads((folder / "performance.json").read_text()),
        "statement": json.loads((folder / "payer_statement.json").read_text()),
    }


def run(case: dict[str, Any], setup: str = "claude", mode: str = "replay", run_no: int = 1, client: Any = None) -> dict[str, Any]:
    model = None
    if setup == "rules":
        raw = rules.extract(case["contract"])
    elif setup == "claude":
        model = agent.call(case["contract"], mode=mode, run=run_no, client=client)
        raw = model["reply"]["terms"]
    else:
        raise ValueError(setup)
    terms = finalize(raw, case["contract"])
    out: dict[str, Any] = {"setup": setup, "terms": {k: terms[k] for k in TERMS}, "evidence": terms["_evidence"]}
    if model:
        out["model"] = {k: model[k] for k in ("model", "input_tokens", "output_tokens", "cost_usd", "latency_s")}
        out["notes"] = {k: v.get("note", "") for k, v in raw.items() if v.get("note")}
        out["cost_usd"] = model["cost_usd"]
    if not complete(terms):
        missing = [k for k in TERMS if terms[k] is None]
        out.update(
            {
                "settlement": None,
                "lines": None,
                "reconciliation": {"status": "blocked", "step": None, "term": None, "difference": None, "explanation": f"Cannot settle: no usable value for {', '.join(missing)}."},
            }
        )
        return out
    s = settle(terms, case["performance"])
    out["lines"] = s["lines"]
    out["settlement"] = s["lines"]["settlement"]
    out["reconciliation"] = reconcile(s["lines"], case["statement"], terms, s["losses"])
    return out
