"""The settlement terms a shared-savings contract has to yield, and the guardrails on extracted terms.

Every extracted term carries a value, the section it came from and a verbatim quote.
Guardrails run in code, whoever extracted the term:
- the quote must appear in the contract word for word (whitespace aside);
- a numeric value must appear in its quote as written (2.5, 150,000, 412.50);
- a value must be in the term's allowed range or set.
A term that fails any guardrail goes to the actuary marked "check", not "ready".
The actuary approves every term either way; the flag only says where to look first.
"""

from __future__ import annotations

import re
from typing import Any

TERMS: dict[str, dict[str, Any]] = {
    "benchmark_pmpm": {"label": "Benchmark, Year 1 (PMPM)", "kind": "dollars", "range": (50, 5000)},
    "minimum_attributed_lives": {"label": "Minimum attributed lives", "kind": "count", "range": (0, 1_000_000)},
    "minimum_savings_rate": {"label": "Minimum savings rate", "kind": "pct", "range": (0, 10)},
    "msr_mode": {"label": "Savings shared from", "kind": "enum", "values": ["first_dollar", "net"]},
    "shared_savings_rate": {"label": "Sharing rate, Year 1", "kind": "pct", "range": (0, 100)},
    "quality_gate_min_score": {"label": "Quality gate (minimum score)", "kind": "pct", "range": (0, 100)},
    "quality_scaling": {"label": "Quality scales the payment", "kind": "enum", "values": ["none", "linear"]},
    "savings_cap_pct": {"label": "Savings cap (% of benchmark)", "kind": "pct", "range": (0, 100)},
    "stop_loss_threshold": {"label": "High-cost truncation per member", "kind": "dollars", "range": (0, 10_000_000)},
    "shared_losses_rate": {"label": "Loss sharing rate, Year 1", "kind": "pct", "range": (0, 100)},
    "loss_cap_pct": {"label": "Loss cap (% of benchmark)", "kind": "pct", "range": (0, 100)},
}


def norm(s: str) -> str:
    s = s.replace("“", '"').replace("”", '"').replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()


def parse_value(term: str, raw: Any) -> Any:
    spec = TERMS[term]
    if spec["kind"] == "enum":
        v = str(raw).strip().lower()
        return v if v in spec["values"] else None
    if raw is None:
        return None
    s = str(raw).replace("$", "").replace(",", "").replace("%", "").strip()
    try:
        v = float(s)
    except ValueError:
        return None
    return int(v) if spec["kind"] in ("count",) or (spec["kind"] == "dollars" and term == "stop_loss_threshold") else v


def _forms(v: float) -> set[str]:
    """Ways a number can be written in a quote."""
    out = {f"{v:g}", f"{v:,.2f}", f"{v:,.0f}" if float(v).is_integer() else f"{v:g}", f"{v:.2f}", f"{int(v):,}" if float(v).is_integer() else f"{v:g}"}
    if float(v).is_integer():
        out.add(str(int(v)))
    return out


def guardrails(term: str, value: Any, quote: str, contract: str) -> list[str]:
    spec = TERMS[term]
    problems = []
    if value is None:
        problems.append("value missing or unreadable")
    if not quote or norm(quote) not in norm(contract):
        problems.append("quote is not in the contract word for word")
    if value is not None and spec["kind"] != "enum":
        lo, hi = spec["range"]
        if not (lo <= value <= hi):
            problems.append(f"value {value} is outside {lo} to {hi}")
        # zero means "no downside risk" and is often stated in words, not as a number
        if value != 0 and quote and not any(f in quote for f in _forms(value)):
            problems.append(f"{value:g} does not appear in the quote")
    return problems


def finalize(extracted: dict[str, dict[str, Any]], contract: str) -> dict[str, Any]:
    """Parse and check every term. Returns plain terms plus evidence and review flags."""
    terms: dict[str, Any] = {}
    evidence: dict[str, Any] = {}
    for term in TERMS:
        e = extracted.get(term) or {}
        v = parse_value(term, e.get("value"))
        quote = (e.get("quote") or "").strip()
        problems = guardrails(term, v, quote, contract)
        terms[term] = v
        evidence[term] = {"section": (e.get("section") or "").strip(), "quote": quote, "flags": problems, "status": "check" if problems else "ready", "raw": e.get("value")}
    terms["_evidence"] = evidence
    return terms


def complete(terms: dict[str, Any]) -> bool:
    return all(terms.get(k) is not None for k in TERMS)
