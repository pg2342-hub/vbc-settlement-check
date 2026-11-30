"""Synthetic value-based care contracts, performance years and payer settlement statements.

Each case is one shared-savings contract between a made-up health plan and a made-up
provider group, the provider group's performance-year results, and the settlement
statement the plan sent. Some statements are right; others carry one planted error.
The answer key (labels.json) is written from what this file planted, not from the pipeline.

Contract text varies the way real contracts do: terms written as words and digits,
the minimum savings rate defined in Article 1 or stated in Article 4, Performance Year 2
terms placed next to Year 1 terms, and amendments that replace a Year 1 term.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from .settle import settle

PAYERS = ["Northfield Health Plan", "Cascade Mutual Health", "Lakeshore Care Plan", "Granite Valley Health", "Redwood Coast Health Plan", "Tri-County Health Alliance"]
PROVIDERS = [
    "Riverbend Primary Care",
    "Summit Physician Partners",
    "Oakview Medical Group",
    "Harborline Health Partners",
    "Prairie Family Physicians",
    "Mesa Primary Care Network",
    "Bluestem Medical Associates",
    "Cedar Ridge Physicians",
]

WORDS = {
    1.0: "one percent",
    1.5: "one and one-half percent",
    2.0: "two percent",
    2.5: "two and one-half percent",
    3.0: "three percent",
    4.0: "four percent",
    5.0: "five percent",
    8.0: "eight percent",
    10.0: "ten percent",
    15.0: "fifteen percent",
    20.0: "twenty percent",
    30.0: "thirty percent",
    40.0: "forty percent",
    45.0: "forty-five percent",
    50.0: "fifty percent",
    55.0: "fifty-five percent",
    60.0: "sixty percent",
    65.0: "sixty-five percent",
    70.0: "seventy percent",
    75.0: "seventy-five percent",
    80.0: "eighty percent",
}
DOLLAR_WORDS = {100000: "one hundred thousand dollars", 150000: "one hundred fifty thousand dollars", 200000: "two hundred thousand dollars", 250000: "two hundred fifty thousand dollars"}

# Which error each case's statement carries (None = the statement is right).
ERRORS = [
    None,
    "wrong_sharing_rate",
    None,
    "no_truncation",
    "msr_mode_flip",
    None,
    "quality_scaling_missed",
    "cap_missed",
    None,
    "stale_benchmark",
    "wrong_sharing_rate",
    None,
    "min_lives_ignored",
    "no_truncation",
    None,
    "msr_mode_flip",
    "wrong_sharing_rate",
    None,
    "cap_missed",
    "quality_scaling_missed",
    None,
    "no_truncation",
    "stale_benchmark",
    None,
]
N = len(ERRORS)


def pct(v: float, words: bool) -> str:
    s = f"{v:g}%"
    return f"{WORDS[v]} ({s})" if words and v in WORDS else s


def dollars(v: int, words: bool) -> str:
    s = f"${v:,}"
    return f"{DOLLAR_WORDS[v]} ({s})" if words and v in DOLLAR_WORDS else s


def _terms(rng: random.Random, i: int, err: str | None) -> dict[str, Any]:
    two_sided = i % 4 == 2 or i % 7 == 5
    t = {
        "benchmark_pmpm": round(rng.choice(range(760, 1240)) / 2, 2),
        "minimum_attributed_lives": rng.choice([1000, 2500, 5000]),
        "minimum_savings_rate": rng.choice([1.0, 2.0, 2.5, 3.0]),
        "msr_mode": rng.choice(["first_dollar", "net"]),
        "shared_savings_rate": rng.choice([40.0, 50.0, 60.0, 75.0]),
        "quality_gate_min_score": rng.choice([60.0, 70.0, 75.0, 80.0]),
        "quality_scaling": rng.choice(["none", "linear"]),
        "savings_cap_pct": rng.choice([10.0, 15.0, 20.0]),
        "stop_loss_threshold": rng.choice([100000, 150000, 250000]),
        "shared_losses_rate": rng.choice([30.0, 40.0, 50.0]) if two_sided else 0.0,
        "loss_cap_pct": rng.choice([4.0, 5.0, 8.0]) if two_sided else 0.0,
    }
    if err == "quality_scaling_missed":
        t["quality_scaling"] = "linear"
    if err == "msr_mode_flip":
        t["shared_losses_rate"], t["loss_cap_pct"] = 0.0, 0.0
    if err == "cap_missed":
        t["savings_cap_pct"] = 10.0
        t["shared_savings_rate"] = 75.0
        t["minimum_savings_rate"] = 1.0
        t["msr_mode"] = "first_dollar"
        t["quality_scaling"] = "none"
        t["shared_losses_rate"], t["loss_cap_pct"] = 0.0, 0.0
    return t


def _performance(rng: random.Random, t: dict[str, Any], err: str | None, i: int) -> dict[str, Any]:
    lives = t["minimum_attributed_lives"] + rng.choice(range(300, 6000, 100))
    if err is None and i == 23:
        lives = t["minimum_attributed_lives"] - 200  # too small to settle; the statement agrees
    if err == "min_lives_ignored":
        lives = t["minimum_attributed_lives"] - rng.choice(range(100, 800, 100))
    member_months = lives * 12 - rng.choice(range(0, lives, 7))
    bench_total = t["benchmark_pmpm"] * member_months
    # savings rate as a fraction of the benchmark, after truncation
    if err == "cap_missed":
        sr = rng.uniform(0.16, 0.2)
    elif err == "msr_mode_flip" or err == "wrong_sharing_rate" or err == "quality_scaling_missed" or err == "stale_benchmark":
        sr = rng.uniform(0.04, 0.09)
    elif t["shared_losses_rate"] and err is None and i in (5, 14):
        sr = -rng.uniform(0.04, 0.07)
    else:
        sr = rng.choice([rng.uniform(0.035, 0.09), rng.uniform(0.035, 0.09), rng.uniform(-0.005, 0.009)])
    n_claimants = rng.choice(range(6, 15))
    claimants = []
    for k in range(n_claimants):
        cost = rng.choice(range(60000, 640000, 500))
        claimants.append({"member_id": f"M{i:02d}{k:03d}", "annual_cost": float(cost)})
    if err == "no_truncation" and all(c["annual_cost"] <= t["stop_loss_threshold"] for c in claimants):
        claimants[0]["annual_cost"] = float(t["stop_loss_threshold"] + 180000)
    excess = sum(max(0.0, c["annual_cost"] - t["stop_loss_threshold"]) for c in claimants)
    truncated = bench_total * (1 - sr)
    total_paid = round(truncated + excess, 2)
    quality = round(rng.uniform(max(t["quality_gate_min_score"] + 2, 72), 96), 1)
    if err is None and i % 6 == 5:
        quality = round(t["quality_gate_min_score"] - rng.uniform(1, 6), 1)  # misses the gate
    return {"attributed_lives": lives, "member_months": member_months, "total_paid": total_paid, "high_cost_claimants": claimants, "quality_score": quality}


def _statement(t: dict[str, Any], perf: dict[str, Any], err: str | None, distractors: dict[str, Any]) -> dict[str, Any]:
    """What the plan sent: the correct calculation, or one planted error."""
    tt = dict(t)
    p = dict(perf)
    opts: dict[str, Any] = {}
    if err == "wrong_sharing_rate":
        tt["shared_savings_rate"] = distractors["wrong_ssr"]
    elif err == "no_truncation":
        tt["stop_loss_threshold"] = 10**12
    elif err == "msr_mode_flip":
        tt["msr_mode"] = "net" if t["msr_mode"] == "first_dollar" else "first_dollar"
    elif err == "quality_scaling_missed":
        tt["quality_scaling"] = "none"
    elif err == "cap_missed":
        opts["skip_cap"] = True
    elif err == "stale_benchmark":
        tt["benchmark_pmpm"] = distractors["benchmark_y2"]
    elif err == "min_lives_ignored":
        tt["minimum_attributed_lives"] = 0
    s = settle(tt, p, **opts)
    if err == "cap_missed":
        s["lines"]["cap_amount"] = settle(t, p)["lines"]["cap_amount"]
    return s["lines"]


def _contract(rng: random.Random, i: int, cid: str, payer: str, provider: str, t: dict[str, Any], amend: str | None, orig: dict[str, Any], d: dict[str, Any]) -> tuple[str, dict[str, str]]:
    """Contract text and the section that governs each term (amendments win)."""
    words = i % 2 == 0
    msr_in_defs = i % 3 == 1
    y2_first = i % 4 == 3
    sec: dict[str, str] = {}
    L: list[str] = []
    L.append("# Value-Based Care Agreement")
    L.append("")
    L.append(
        f'This Value-Based Care Agreement (the "Agreement") is entered into by {payer} (the "Plan") and {provider} (the "Provider Group"), effective January 1, 2026. Contract reference {cid.upper()}.'
    )
    L.append("")
    L.append("## Article 1. Definitions")
    L.append("")
    L.append('1.1 "Attributed Member" means a Plan member attributed to the Provider Group under Article 2.')
    L.append('1.2 "Benchmark" means the per member per month (PMPM) total cost of care target in Section 3.1.')
    if msr_in_defs:
        L.append(f'1.3 "Minimum Savings Rate" or "MSR" means {pct(orig["minimum_savings_rate"], words)} of Benchmark Expenditure.')
        sec["minimum_savings_rate"] = "1.3"
    L.append('1.4 "Benchmark Expenditure" means the Benchmark multiplied by Attributed Member months in the Performance Year.')
    L.append('1.5 "Performance Year 1" means January 1, 2026 through December 31, 2026, and "Performance Year 2" means calendar year 2027.')
    L.append("")
    L.append("## Article 2. Attribution")
    L.append("")
    L.append("2.1 Members are attributed to the Provider Group by plurality of primary care visits over the prior 24 months.")
    if i % 2:
        L.append(f"2.2 Minimum Population. Shared savings and shared losses apply only if at least {orig['minimum_attributed_lives']:,} Attributed Members are attributed for the Performance Year.")
    else:
        L.append(
            f"2.2 Minimum Population. If fewer than {orig['minimum_attributed_lives']:,} members are attributed in a Performance Year, no shared savings or shared losses will be calculated for that year."
        )
    sec["minimum_attributed_lives"] = "2.2"
    L.append("2.3 The parties will exchange attribution files within 30 days after the end of each calendar quarter.")
    L.append("")
    L.append("## Article 3. Benchmark and Total Cost of Care")
    L.append("")
    L.append(
        f"3.1 Benchmark. The Benchmark for Performance Year 1 is ${orig['benchmark_pmpm']:,.2f} PMPM. For Performance Year 2 the Benchmark will be ${d['benchmark_y2']:,.2f} PMPM, reflecting a trend of {d['trend']:g}%."
    )
    sec["benchmark_pmpm"] = "3.1"
    L.append(
        f"3.2 High-Cost Claimant Truncation. Total cost of care for any single Attributed Member is capped at {dollars(orig['stop_loss_threshold'], words)} per Performance Year; amounts above that level are excluded from the calculation."
    )
    sec["stop_loss_threshold"] = "3.2"
    L.append("3.3 Claims incurred in the Performance Year and paid within 90 days after it ends are included.")
    L.append("")
    L.append("## Article 4. Shared Savings")
    L.append("")
    if msr_in_defs:
        thr = "4.1 Savings Threshold. The Provider Group earns shared savings only if savings equal or exceed the MSR."
    else:
        thr = f"4.1 Savings Threshold. The Provider Group earns shared savings only if savings equal or exceed a Minimum Savings Rate of {pct(orig['minimum_savings_rate'], words)} of Benchmark Expenditure."
        sec["minimum_savings_rate"] = "4.1"
    if orig["msr_mode"] == "first_dollar":
        mode = rng.choice(
            ["Once the threshold is met, shared savings are calculated from the first dollar of savings.", "When savings meet the threshold, all savings are shared, starting from the first dollar."]
        )
    else:
        mode = rng.choice(
            ["Only savings in excess of the Minimum Savings Rate are shared.", "Shared savings are calculated on the portion of savings above the threshold, not on the savings needed to reach it."]
        )
    L.append(f"{thr} {mode}")
    sec["msr_mode"] = "4.1"
    y1 = f"For Performance Year 1, the Provider Group receives {pct(orig['shared_savings_rate'], words)} of shared savings."
    y2 = f"For Performance Year 2, the sharing rate increases to {pct(d['ssr_y2'], words)}."
    L.append(f"4.2 Sharing Rate. {y2 + ' ' + y1 if y2_first else y1 + ' ' + y2}")
    sec["shared_savings_rate"] = "4.2"
    if orig["quality_scaling"] == "linear":
        q = "The shared savings payment is then multiplied by the Provider Group's Quality Score, expressed as a fraction."
    else:
        q = "Meeting the gate entitles the Provider Group to the full sharing rate; the Quality Score does not otherwise adjust the payment."
    L.append(f"4.3 Quality Gate. The Provider Group must achieve a Quality Score of at least {pct(orig['quality_gate_min_score'], False)} to receive any shared savings. {q}")
    sec["quality_gate_min_score"] = "4.3"
    sec["quality_scaling"] = "4.3"
    L.append(f"4.4 Cap. Shared savings payments for a Performance Year shall not exceed {pct(orig['savings_cap_pct'], words)} of Benchmark Expenditure.")
    sec["savings_cap_pct"] = "4.4"
    L.append("")
    if orig["shared_losses_rate"]:
        L.append("## Article 5. Shared Losses")
        L.append("")
        L.append(
            f"5.1 If total cost of care exceeds Benchmark Expenditure by at least the Minimum Savings Rate, the Provider Group pays the Plan {pct(orig['shared_losses_rate'], words)} of the losses, calculated the same way as savings under Section 4.1."
        )
        L.append(f"5.2 Shared losses for a Performance Year shall not exceed {pct(orig['loss_cap_pct'], words)} of Benchmark Expenditure.")
        sec["shared_losses_rate"], sec["loss_cap_pct"] = "5.1", "5.2"
    else:
        L.append("## Article 5. Downside Risk")
        L.append("")
        L.append(
            f"5.1 The Provider Group bears no shared losses in Performance Year 1. The parties intend to negotiate two-sided risk for Performance Year 2 with a loss sharing rate of {pct(d['loss_y2'], False)}."
        )
        sec["shared_losses_rate"], sec["loss_cap_pct"] = "5.1", "5.1"
    L.append("")
    L.append("## Article 6. Settlement")
    L.append("")
    L.append("6.1 The Plan will deliver a settlement statement within 180 days after the end of each Performance Year, showing each step of the calculation.")
    L.append("6.2 The Provider Group may dispute a settlement statement in writing within 60 days of receipt.")
    if amend:
        L.append("")
        L.append("## Amendment No. 1")
        L.append("")
        L.append("Effective June 1, 2026, the parties amend the Agreement as follows.")
        if amend == "shared_savings_rate":
            L.append(
                f"A1. Section 4.2 is deleted and replaced with: For Performance Year 1, the Provider Group receives {pct(t['shared_savings_rate'], False)} of shared savings. For Performance Year 2, the sharing rate is {pct(d['ssr_y2'], False)}."
            )
        elif amend == "stop_loss_threshold":
            L.append(f"A1. In Section 3.2, the truncation level is changed to ${t['stop_loss_threshold']:,} per Attributed Member per Performance Year.")
        elif amend == "minimum_savings_rate":
            L.append(f"A1. The Minimum Savings Rate is changed to {pct(t['minimum_savings_rate'], False)} of Benchmark Expenditure for all Performance Years.")
        sec[amend] = "Amendment No. 1"
        L.append("A2. All other terms remain in effect.")
    return "\n".join(L) + "\n", sec


def make(i: int) -> dict[str, Any]:
    rng = random.Random(9100 + i)
    err = ERRORS[i]
    cid = f"vbc-{i + 1:02d}"
    t = _terms(rng, i, err)
    d = {
        "trend": rng.choice([3.0, 3.5, 4.0, 4.5]),
        "ssr_y2": None,
        "loss_y2": rng.choice([30.0, 40.0]),
    }
    d["benchmark_y2"] = round(t["benchmark_pmpm"] * (1 + d["trend"] / 100), 2)
    d["ssr_y2"] = min(80.0, t["shared_savings_rate"] + rng.choice([5.0, 10.0]))
    orig = dict(t)
    amend = None
    if i % 3 == 0 and err not in ("cap_missed", "msr_mode_flip", "min_lives_ignored"):
        amend = ["shared_savings_rate", "stop_loss_threshold", "minimum_savings_rate"][(i // 3) % 3]
        if amend == "shared_savings_rate":
            orig["shared_savings_rate"] = t["shared_savings_rate"] + rng.choice([5.0, 10.0])
            if orig["shared_savings_rate"] > 75:
                orig["shared_savings_rate"] = t["shared_savings_rate"] - 5.0
            d["ssr_y2"] = min(80.0, max(t["shared_savings_rate"], orig["shared_savings_rate"]) + 5.0)
        elif amend == "stop_loss_threshold":
            orig["stop_loss_threshold"] = {100000: 150000, 150000: 250000, 250000: 150000}[t["stop_loss_threshold"]]
        else:
            orig["minimum_savings_rate"] = {1.0: 2.0, 2.0: 3.0, 2.5: 2.0, 3.0: 2.0}[t["minimum_savings_rate"]]
    # the wrong sharing rate a statement might use: the pre-amendment rate when there is one, else Year 2's
    d["wrong_ssr"] = orig["shared_savings_rate"] if amend == "shared_savings_rate" else d["ssr_y2"]
    perf = _performance(rng, t, err, i)
    payer, provider = PAYERS[i % len(PAYERS)], PROVIDERS[(i * 3) % len(PROVIDERS)]
    text, sec = _contract(rng, i, cid, payer, provider, t, amend, orig, d)
    statement = _statement(t, perf, err, d)
    truth = settle(t, perf)
    return {
        "id": cid,
        "contract": text,
        "performance": perf,
        "statement": statement,
        "label": {
            "terms": t,
            "sections": sec,
            "amended": amend,
            "error": err,
            "settlement": truth["lines"]["settlement"],
            "break_step": first_break(truth["lines"], statement),
            "payer": payer,
            "provider": provider,
        },
    }


def first_break(ours: dict[str, Any], theirs: dict[str, Any]) -> str | None:
    from .settle import STEPS, same

    for s in STEPS:
        if not same(ours[s], theirs[s], s):
            return s
    return None


def write(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    labels = {}
    for i in range(N):
        c = make(i)
        d = out / c["id"]
        d.mkdir(exist_ok=True)
        (d / "contract.md").write_text(c["contract"])
        (d / "performance.json").write_text(json.dumps(c["performance"], indent=1) + "\n")
        (d / "payer_statement.json").write_text(json.dumps(c["statement"], indent=1) + "\n")
        labels[c["id"]] = c["label"]
    (out / "labels.json").write_text(json.dumps(labels, indent=1) + "\n")
