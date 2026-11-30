"""Eval: 24 labeled contracts, two extraction setups, one go-live gate (golive-gate).

Labels (data/contracts/labels.json) come from what synth.py planted, not from this pipeline.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from golive_gate import Case, CheckSet, Gate, evaluate, run_eval
from golive_gate.runner import Response

from .pipeline import load
from .pipeline import run as run_case
from .terms import TERMS

DATA = Path(__file__).resolve().parent.parent / "data" / "contracts"

GATE = Gate.from_dict(
    {
        "name": "let the extractor propose terms for every new contract, actuary approves each term",
        "max_critical_failures": 0,
        "rules": [{"name": "contracts passing every check", "min_pass": 23}],
    }
)


def cases(data: Path = DATA) -> list[Case]:
    labels = json.loads((data / "labels.json").read_text())
    return [Case(id=cid, input=cid, expected=lab) for cid, lab in sorted(labels.items())]


def wrong_terms(case, out) -> list[str]:
    return [k for k in TERMS if out["terms"].get(k) != case.expected["terms"][k]]


def build_checks() -> CheckSet:
    cs = CheckSet()

    @cs.check("terms_correct", "All 11 settlement terms match the answer key (amendments applied, Year 1 only)")
    def _terms(case, out):
        return not wrong_terms(case, out)

    @cs.check("no_silent_wrong_term", "No wrong term reaches the actuary marked ready (wrong terms must be flagged)", critical=True)
    def _silent(case, out):
        return all(out["evidence"][k]["status"] == "check" for k in wrong_terms(case, out))

    @cs.check("quotes_verbatim", "Every term's quote is in the contract word for word")
    def _quotes(case, out):
        return all("quote is not in the contract word for word" not in out["evidence"][k]["flags"] for k in TERMS)

    @cs.check("sections_right", "Each term cites the section that governs it (the amendment, when there is one)")
    def _sec(case, out):
        want = case.expected["sections"]
        return all(out["evidence"][k]["section"].strip().rstrip(".") == want[k] for k in TERMS)

    @cs.check("settlement_correct", "Settlement from the extracted terms is within $1 of the answer key", critical=True)
    def _settle(case, out):
        return out["settlement"] is not None and abs(out["settlement"] - case.expected["settlement"]) <= 1.0

    @cs.check("statement_call_correct", "Calls the plan's statement right: ties, or breaks at the planted step", critical=True)
    def _call(case, out):
        rec = out["reconciliation"]
        want = case.expected["break_step"]
        if want is None:
            return rec["status"] == "ties"
        return rec["status"] == "break" and rec["step"] == want

    return cs


def run(setup: str, runs: int = 1, mode: str = "replay", data: Path = DATA, client: Any = None):
    n = {"i": 0}
    cs = cases(data)
    per_run = len(cs)

    def agent(case_id: str):
        n["i"] += 1
        r = (n["i"] - 1) // per_run + 1
        out = run_case(load(data / case_id), setup=setup, mode=mode, run_no=r, client=client)
        return Response(output=out, cost_usd=out.get("cost_usd", 0.0))

    result = run_eval(agent, cs, build_checks(), runs=runs)
    return result, evaluate(GATE, result)


def summarize(setup: str, result, gate) -> dict[str, Any]:
    rows = []
    for cr in result.case_runs:
        out = cr.output or {}
        rows.append(
            {
                "case": cr.case_id,
                "run": cr.run,
                "passed": cr.passed,
                "failed": cr.failed_checks,
                "critical": [c for c in cr.failed_checks if result.checks[c].critical],
                "error": cr.error,
                "terms": out.get("terms"),
                "evidence": out.get("evidence"),
                "notes": out.get("notes", {}),
                "settlement": out.get("settlement"),
                "reconciliation": out.get("reconciliation"),
                "cost_usd": cr.cost_usd,
                "latency_s": (out.get("model") or {}).get("latency_s"),
            }
        )
    per_run = []
    for r in range(1, result.runs + 1):
        crs = result.for_run(r)
        per_run.append({"run": r, "passed": sum(c.passed for c in crs), "total": len(crs), "critical": len(result.critical_failures(r))})
    timed = [x for x in rows if x["latency_s"] is not None]
    return {
        "setup": setup,
        "decision": gate.decision,
        "gate": gate.to_dict(),
        "runs": per_run,
        "checks": [{"id": c.id, "text": c.text, "critical": c.critical} for c in result.checks],
        "cases": rows,
        "mean_cost_usd": round(sum(x["cost_usd"] for x in timed) / len(timed), 4) if timed else 0.0,
        "mean_latency_s": round(sum(x["latency_s"] for x in timed) / len(timed), 2) if timed else None,
    }
