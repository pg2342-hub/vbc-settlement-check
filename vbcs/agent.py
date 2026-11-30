"""The judgment step: Claude reads the contract and proposes each settlement term.

Claude returns, for each term, a value, the section and a verbatim quote. Code then applies
the guardrails in terms.py, and the actuary approves every term before any settlement runs.
Claude does not compute the settlement; settle.py does, from approved terms.

Replies are recorded to recordings/claude (one file per contract and run) so CI and the demo
page replay them without an API key.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from .terms import TERMS

MODEL = "claude-opus-5-5"
PRICE_PER_1M = (4.0, 20.0)  # input, output USD
RECORDINGS = Path(__file__).resolve().parent.parent / "recordings" / "claude"

SYSTEM = """You are onboarding a value-based care contract for settlement. An actuary will approve
every term you propose before any settlement is calculated, so give the evidence for each one.

Read the whole contract, including any amendments, and report the terms that govern the
Performance Year 1 settlement:

- benchmark_pmpm: the Year 1 benchmark, dollars per member per month (number, e.g. 412.50)
- minimum_attributed_lives: the minimum attributed population for savings or losses to apply (number)
- minimum_savings_rate: the minimum savings rate, percent of benchmark expenditure (number, e.g. 2.5)
- msr_mode: "first_dollar" if, once the threshold is met, all savings are shared; "net" if only
  savings above the threshold are shared
- shared_savings_rate: the provider's Year 1 share of savings, percent (number)
- quality_gate_min_score: the minimum quality score to receive savings, percent (number)
- quality_scaling: "linear" if the payment is multiplied by the quality score, else "none"
- savings_cap_pct: the cap on shared savings, percent of benchmark expenditure (number)
- stop_loss_threshold: the per-member annual cost truncation level, dollars (number)
- shared_losses_rate: the provider's Year 1 share of losses, percent; 0 if it bears no losses in Year 1
- loss_cap_pct: the cap on shared losses, percent of benchmark expenditure; 0 if it bears no losses in Year 1

Rules:
- An amendment that replaces or changes a term overrides the original clause. Cite the amendment.
- Use Performance Year 1 values only. Year 2 terms, intentions and trends do not apply.
- value: digits only, no $ or % or commas, or the exact enum word.
- section: the section number (e.g. "4.2") or "Amendment No. 1".
- quote: copy one sentence from the contract word for word that states the value. For a 0 that
  comes from the provider bearing no losses, quote the sentence that says so.
- note: one short sentence on anything the actuary should double-check, or an empty string."""

TERM_SCHEMA = {
    "type": "object",
    "properties": {"value": {"type": "string"}, "section": {"type": "string"}, "quote": {"type": "string"}, "note": {"type": "string"}},
    "required": ["value", "section", "quote", "note"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {"terms": {"type": "object", "properties": {k: TERM_SCHEMA for k in TERMS}, "required": list(TERMS), "additionalProperties": False}},
    "required": ["terms"],
    "additionalProperties": False,
}


def _key(payload: str, run: int) -> str:
    return f"{hashlib.sha256(payload.encode()).hexdigest()[:16]}-r{run}"


def call(contract: str, mode: str = "replay", run: int = 1, client: Any = None) -> dict[str, Any]:
    """mode: replay (recordings only), record (call Claude and save), live (call, don't save)."""
    path = RECORDINGS / f"{_key(SYSTEM + contract, run)}.json"
    if mode == "replay":
        if not path.exists():
            raise LookupError(f"no recorded reply for this contract (run {run}); record with --mode record")
        return json.loads(path.read_text())
    if client is None:
        import anthropic

        client = anthropic.Anthropic()
    t0 = time.perf_counter()
    # Structured JSON output matching the schema. A policy decline re-runs on the
    # recommended fallback model inside the same call.
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": f"Contract:\n\n{contract}"}],
    )
    latency = time.perf_counter() - t0
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to read this contract")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Claude's reply was cut off at max_tokens")
    text = next(b.text for b in resp.content if getattr(b, "type", "") == "text")
    reply = json.loads(text)
    u = resp.usage
    rec = {
        "model": getattr(resp, "model", MODEL),
        "run": run,
        "reply": reply,
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cost_usd": round((u.input_tokens * PRICE_PER_1M[0] + u.output_tokens * PRICE_PER_1M[1]) / 1e6, 5),
        "latency_s": round(latency, 2),
    }
    if mode == "record":
        RECORDINGS.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rec, indent=1))
    return rec
