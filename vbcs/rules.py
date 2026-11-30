"""Baseline extractor: keyword and pattern matching, first match wins.

This is what a quick script does: find the clause by its heading or key phrase and read the
first number in it. It has no idea which Performance Year a number belongs to and does not
read amendments, which is the point of comparing it with Claude.
"""

from __future__ import annotations

import re
from typing import Any

NUM = r"\$?([\d,]+(?:\.\d+)?)"


def _sentence_with(text: str, pattern: str) -> tuple[str, str] | None:
    for line in text.splitlines():
        m = re.search(pattern, line, flags=re.I)
        if m:
            sec = re.match(r"^(\d+\.\d+|A\d)", line.strip())
            return line.strip(), (sec.group(1) if sec else "")
    return None


def _first_number(s: str, after: str = "") -> str | None:
    if after:
        i = s.lower().find(after.lower())
        s = s[i + len(after) :] if i >= 0 else s
    m = re.search(NUM + r"\s*%?\)?", s)
    return m.group(1) if m else None


def extract(contract: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}

    def put(term, found, after="", value=None):
        if not found:
            out[term] = {"value": None, "section": "", "quote": ""}
            return
        line, sec = found
        out[term] = {"value": value if value is not None else _first_number(line, after), "section": sec, "quote": line}

    put("benchmark_pmpm", _sentence_with(contract, r"^3\.1 Benchmark"), "1 is $")
    pop = _sentence_with(contract, r"Minimum Population")
    put("minimum_attributed_lives", pop, "at least" if pop and "at least" in pop[0] else "fewer than")
    msr = _sentence_with(contract, r'"Minimum Savings Rate" or "MSR" means') or _sentence_with(contract, r"Minimum Savings Rate of")
    put("minimum_savings_rate", msr, "means" if msr and "means" in msr[0] else "Rate of")
    thr = _sentence_with(contract, r"^4\.1 Savings Threshold")
    mode = None
    if thr:
        mode = "net" if re.search(r"in excess of the Minimum Savings Rate", thr[0]) else "first_dollar"
    put("msr_mode", thr, value=mode)
    put("shared_savings_rate", _sentence_with(contract, r"^4\.2 Sharing Rate"), "receives")
    put("quality_gate_min_score", _sentence_with(contract, r"Quality Score of at least"), "at least")
    q = _sentence_with(contract, r"^4\.3 Quality Gate")
    put("quality_scaling", q, value=("linear" if q and "multiplied by" in q[0] else "none"))
    put("savings_cap_pct", _sentence_with(contract, r"^4\.4 Cap"), "exceed")
    put("stop_loss_threshold", _sentence_with(contract, r"Truncation"), "capped at")
    loss = _sentence_with(contract, r"pays the Plan .* of the losses")
    if loss:
        put("shared_losses_rate", loss, "pays the Plan")
        put("loss_cap_pct", _sentence_with(contract, r"Shared losses for a Performance Year shall not exceed"), "exceed")
    else:
        none = _sentence_with(contract, r"no shared losses")
        put("shared_losses_rate", none, value="0")
        put("loss_cap_pct", none, value="0")
    return out
