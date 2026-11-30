import json
from types import SimpleNamespace

import pytest

from vbcs import agent, rules
from vbcs.evals import DATA
from vbcs.pipeline import load, run
from vbcs.settle import reconcile, settle
from vbcs.synth import N, make
from vbcs.terms import finalize, guardrails

TERMS = {
    "benchmark_pmpm": 500.0,
    "minimum_attributed_lives": 1000,
    "minimum_savings_rate": 2.0,
    "msr_mode": "first_dollar",
    "shared_savings_rate": 50.0,
    "quality_gate_min_score": 70.0,
    "quality_scaling": "none",
    "savings_cap_pct": 10.0,
    "stop_loss_threshold": 100000,
    "shared_losses_rate": 0.0,
    "loss_cap_pct": 0.0,
}
PERF = {"attributed_lives": 2000, "member_months": 24000, "total_paid": 11_550_000.0, "high_cost_claimants": [{"member_id": "a", "annual_cost": 250000.0}], "quality_score": 80.0}


def test_settlement_by_hand():
    # benchmark 12,000,000; truncation removes 150,000 so cost 11,400,000; savings 600,000 = 5%
    s = settle(TERMS, PERF)["lines"]
    assert s["benchmark_expenditure"] == 12_000_000
    assert s["truncated_cost"] == 11_400_000
    assert s["savings_rate_pct"] == 5.0
    assert s["shareable_amount"] == 600_000
    assert s["settlement"] == 300_000


def test_net_mode_quality_scaling_and_cap():
    t = {**TERMS, "msr_mode": "net", "quality_scaling": "linear"}
    s = settle(t, PERF)["lines"]
    assert s["shareable_amount"] == 600_000 - 240_000
    assert s["settlement"] == pytest.approx(360_000 * 0.5 * 0.8)
    capped = settle({**TERMS, "savings_cap_pct": 1.0}, PERF)["lines"]
    assert capped["settlement"] == 120_000


def test_gates_block_payment():
    assert settle(TERMS, {**PERF, "quality_score": 69.9})["lines"]["settlement"] == 0
    assert settle(TERMS, {**PERF, "attributed_lives": 999})["lines"]["settlement"] == 0
    assert settle({**TERMS, "minimum_savings_rate": 6.0}, PERF)["lines"]["settlement"] == 0


def test_two_sided_losses():
    t = {**TERMS, "shared_losses_rate": 40.0, "loss_cap_pct": 5.0}
    s = settle(t, {**PERF, "total_paid": 12_750_000.0})["lines"]  # cost 12.6M, losses 600,000
    assert s["settlement"] == -240_000
    assert settle(TERMS, {**PERF, "total_paid": 12_750_000.0})["lines"]["settlement"] == 0


def test_reconcile_finds_first_step_and_cites_clause():
    ours = settle(TERMS, PERF)
    theirs = settle({**TERMS, "shared_savings_rate": 60.0}, PERF)["lines"]
    t = {**TERMS, "_evidence": {"shared_savings_rate": {"section": "4.2", "quote": "receives 50% of shared savings"}}}
    r = reconcile(ours["lines"], theirs, t, ours["losses"])
    assert r["status"] == "break" and r["step"] == "gross_share" and "Section 4.2" in r["explanation"]
    assert reconcile(ours["lines"], ours["lines"], t, False)["status"] == "ties"


def test_guardrails():
    c = "4.2 Sharing Rate. For Performance Year 1, the Provider Group receives fifty percent (50%) of shared savings."
    assert guardrails("shared_savings_rate", 50.0, c[17:], c) == []
    assert any("not in the contract" in p for p in guardrails("shared_savings_rate", 50.0, "receives 50% of savings", c))
    assert any("does not appear" in p for p in guardrails("shared_savings_rate", 60.0, c[17:], c))
    assert any("outside" in p for p in guardrails("minimum_savings_rate", 25.0, "25", "25"))


def test_synth_is_deterministic_and_labels_match_disk():
    labels = json.loads((DATA / "labels.json").read_text())
    assert len(labels) == N == 24
    for i in (0, 7, 23):
        c = make(i)
        assert (DATA / c["id"] / "contract.md").read_text() == c["contract"]
        assert labels[c["id"]]["settlement"] == c["label"]["settlement"]


def test_planted_errors_break_where_expected():
    labels = json.loads((DATA / "labels.json").read_text())
    want = {
        "wrong_sharing_rate": "gross_share",
        "no_truncation": "truncated_cost",
        "msr_mode_flip": "shareable_amount",
        "quality_scaling_missed": "quality_factor",
        "cap_missed": "settlement",
        "stale_benchmark": "benchmark_expenditure",
        "min_lives_ignored": "eligible",
        None: None,
    }
    for lab in labels.values():
        assert lab["break_step"] == want[lab["error"]]


def test_rules_baseline_reads_plain_terms():
    case = load(DATA / "vbc-03")
    out = run(case, setup="rules")
    assert out["reconciliation"]["status"] == "ties"


def test_rules_baseline_misses_amendment_silently():
    out = run(load(DATA / "vbc-01"), setup="rules")
    assert out["terms"]["shared_savings_rate"] == 65.0  # the replaced Year 1 rate
    assert out["evidence"]["shared_savings_rate"]["status"] == "ready"  # quote is real, so guardrails pass


class FakeClient:
    def __init__(self, reply):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.reply = reply

    def _create(self, **kw):
        assert kw["output_config"]["format"]["type"] == "json_schema"
        return SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(self.reply))], usage=SimpleNamespace(input_tokens=1000, output_tokens=500), model="claude-opus-5-5"
        )


def test_claude_path_with_fake_client():
    case = load(DATA / "vbc-01")
    labels = json.loads((DATA / "labels.json").read_text())["vbc-01"]
    raw = rules.extract(case["contract"])
    for k, v in labels["terms"].items():
        raw[k]["value"] = str(v)
        raw[k]["note"] = ""
    raw["shared_savings_rate"].update(section="Amendment No. 1", quote="For Performance Year 1, the Provider Group receives 60% of shared savings.")
    out = run(case, setup="claude", mode="live", client=FakeClient({"terms": raw}))
    assert out["settlement"] == pytest.approx(labels["settlement"], abs=1)
    assert out["reconciliation"]["status"] == "ties"
    assert out["model"]["cost_usd"] == pytest.approx((1000 * 4 + 500 * 20) / 1e6)


def test_finalize_flags_missing():
    t = finalize({}, "text")
    assert all(e["status"] == "check" for e in t["_evidence"].values())


def test_schema_covers_every_term():
    from vbcs.terms import TERMS as ALL

    assert set(agent.SCHEMA["properties"]["terms"]["required"]) == set(ALL)
