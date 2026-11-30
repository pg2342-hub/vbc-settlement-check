"""Settlement calculator and statement reconciliation.

settle() runs a shared-savings settlement step by step from approved contract terms and
the performance-year results. reconcile() compares those steps with the plan's statement
and explains the first step that differs, citing the contract clause that governs it.
"""

from __future__ import annotations

from typing import Any

STEPS = [
    "eligible",
    "benchmark_expenditure",
    "truncated_cost",
    "savings",
    "savings_rate_pct",
    "threshold_met",
    "quality_gate_met",
    "quality_factor",
    "shareable_amount",
    "gross_share",
    "cap_amount",
    "settlement",
]

STEP_NAMES = {
    "eligible": "Eligibility (minimum attributed lives)",
    "benchmark_expenditure": "Benchmark expenditure",
    "truncated_cost": "Total cost after high-cost truncation",
    "savings": "Savings (or losses)",
    "savings_rate_pct": "Savings rate",
    "threshold_met": "Minimum savings rate met",
    "quality_gate_met": "Quality gate met",
    "quality_factor": "Quality adjustment",
    "shareable_amount": "Amount shared",
    "gross_share": "Provider share before the cap",
    "cap_amount": "Cap",
    "settlement": "Settlement",
}

# The contract term that governs each step, for savings and for losses.
GOVERNS = {
    "eligible": "minimum_attributed_lives",
    "benchmark_expenditure": "benchmark_pmpm",
    "truncated_cost": "stop_loss_threshold",
    "savings": "stop_loss_threshold",
    "savings_rate_pct": "benchmark_pmpm",
    "threshold_met": "minimum_savings_rate",
    "quality_gate_met": "quality_gate_min_score",
    "quality_factor": "quality_scaling",
    "shareable_amount": "msr_mode",
    "gross_share": "shared_savings_rate",
    "cap_amount": "savings_cap_pct",
    "settlement": "savings_cap_pct",
}
GOVERNS_LOSS = {**GOVERNS, "gross_share": "shared_losses_rate", "cap_amount": "loss_cap_pct", "settlement": "loss_cap_pct"}


def r2(x: float) -> float:
    return round(x + 0.0, 2)


TOL = {"savings_rate_pct": 0.001, "quality_factor": 0.0001}


def same(a: Any, b: Any, step: str = "") -> bool:
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return a == b
    return abs(float(a) - float(b)) <= TOL.get(step, 1.0)  # dollar steps allow a dollar of rounding


def settle(terms: dict[str, Any], perf: dict[str, Any], skip_cap: bool = False) -> dict[str, Any]:
    t = terms
    lines: dict[str, Any] = {}
    lines["eligible"] = perf["attributed_lives"] >= t["minimum_attributed_lives"]
    bench = t["benchmark_pmpm"] * perf["member_months"]
    lines["benchmark_expenditure"] = r2(bench)
    excess = sum(max(0.0, c["annual_cost"] - t["stop_loss_threshold"]) for c in perf["high_cost_claimants"])
    cost = perf["total_paid"] - excess
    lines["truncated_cost"] = r2(cost)
    savings = bench - cost
    lines["savings"] = r2(savings)
    rate = savings / bench * 100 if bench else 0.0
    lines["savings_rate_pct"] = round(rate, 3)
    msr = t["minimum_savings_rate"]
    losses = savings < 0
    two_sided = t["shared_losses_rate"] > 0
    if not losses:
        met = rate >= msr
    else:
        met = two_sided and -rate >= msr
    lines["threshold_met"] = met
    q_ok = perf["quality_score"] >= t["quality_gate_min_score"]
    lines["quality_gate_met"] = q_ok if not losses else None
    if losses:
        qf = 1.0
    else:
        qf = perf["quality_score"] / 100 if t["quality_scaling"] == "linear" else 1.0
    lines["quality_factor"] = round(qf, 4)
    shareable = 0.0
    if lines["eligible"] and met and (losses or q_ok):
        base = abs(savings)
        shareable = base - msr / 100 * bench if t["msr_mode"] == "net" else base
    lines["shareable_amount"] = r2(shareable)
    rate_used = t["shared_losses_rate"] if losses else t["shared_savings_rate"]
    gross = shareable * rate_used / 100 * qf
    lines["gross_share"] = r2(gross)
    cap = (t["loss_cap_pct"] if losses else t["savings_cap_pct"]) / 100 * bench
    lines["cap_amount"] = r2(cap)
    final = gross if skip_cap else min(gross, cap)
    lines["settlement"] = r2(-final if losses else final)
    return {"lines": lines, "losses": losses}


def money(x: float) -> str:
    return f"${x:,.2f}" if x >= 0 else f"-${-x:,.2f}"


def fmt(step: str, v: Any) -> str:
    if isinstance(v, bool) or v is None:
        return {True: "yes", False: "no", None: "n/a"}[v]
    if step == "savings_rate_pct":
        return f"{v:.2f}%"
    if step == "quality_factor":
        return f"{v:g}"
    return money(v)


def reconcile(ours: dict[str, Any], theirs: dict[str, Any], terms: dict[str, Any], losses: bool) -> dict[str, Any]:
    """Compare step by step. Returns status, the first differing step, and an explanation."""
    gov = GOVERNS_LOSS if losses else GOVERNS
    for s in STEPS:
        if not same(ours[s], theirs[s], s):
            term = gov[s]
            info = terms.get("_evidence", {}).get(term, {})
            diff = ours["settlement"] - theirs["settlement"]
            where = info.get("section") or "the contract"
            quote = info.get("quote")
            why = f"The statement's settlement is {money(abs(diff))} {'lower' if diff > 0 else 'higher'} than the contract supports. "
            why += f"The difference starts at {STEP_NAMES[s].lower()}: the statement shows {fmt(s, theirs[s])}, the contract terms give {fmt(s, ours[s])}. "
            why += f"Governing clause: Section {where}" if where[0].isdigit() else f"Governing clause: {where}"
            why += f' ("{quote}").' if quote else "."
            return {"status": "break", "step": s, "term": term, "difference": round(diff, 2), "explanation": why}
    return {"status": "ties", "step": None, "term": None, "difference": 0.0, "explanation": "The statement ties to the contract at every step."}
