"""Build docs/index.html from results/*.json (run the evals first).

python scripts/build_demo.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vbcs.evals import DATA  # noqa: E402
from vbcs.settle import STEP_NAMES, STEPS, fmt, money  # noqa: E402
from vbcs.terms import TERMS  # noqa: E402

REPO = "vbc-settlement-check"
RES = ROOT / "results"
LABELS = json.loads((DATA / "labels.json").read_text())
SETUPS = [
    ("rules", "Pattern matching", "Finds each clause by its heading or phrase and reads the first number; same guardrails"),
    ("claude", "Claude + guardrails", "Claude proposes each term with section and quote; code checks every proposal"),
]
ERR = {
    None: "Statement is right",
    "wrong_sharing_rate": "Wrong sharing rate (replaced by amendment, or Year 2)",
    "no_truncation": "High-cost claimants not truncated",
    "msr_mode_flip": "Savings shared from the wrong dollar",
    "quality_scaling_missed": "Quality adjustment skipped",
    "cap_missed": "Cap not applied",
    "stale_benchmark": "Year 2 benchmark used",
    "min_lives_ignored": "Paid below the minimum population",
}
FEATURED = "vbc-01"
SHORT = {
    "terms_correct": "a term wrong",
    "no_silent_wrong_term": "wrong term marked READY",
    "quotes_verbatim": "quote not verbatim",
    "sections_right": "wrong section",
    "settlement_correct": "settlement wrong",
    "statement_call_correct": "statement called wrong",
}


def load(setup):
    p = RES / f"{setup}.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text())
    bad = [c["case"] for c in d["cases"] if c.get("error")]
    if bad:
        raise SystemExit(f"{p.name} has {len(bad)} cases that raised errors; fix and re-run first")
    return d


def status(res, cid):
    rows = [r for r in res["cases"] if r["case"] == cid]
    if any(r["critical"] for r in rows):
        return "crit"
    return "pass" if all(r["passed"] for r in rows) else "fail"


def verdict_row(key, name, desc, res):
    n = len(LABELS)
    cells = []
    for i, cid in enumerate(sorted(LABELS), 1):
        st = status(res, cid)
        word = {"pass": "passed", "fail": "failed", "crit": "failed with a critical error"}[st]
        cells.append(f'<a class="cell {st}" href="#c-{cid}" data-case="{cid}" aria-label="{escape(name)}, contract {i} {word}"></a>')
    runs = res["runs"]
    worst = min(r["passed"] for r in runs)
    crit = max(sum(1 for c in res["cases"] if c["run"] == r["run"] and c["critical"]) for r in runs)
    runs_txt = f"lowest of {len(runs)} runs" if len(runs) > 1 else "one run"
    go = res["decision"] == "go"
    return f"""<div class="vrow"><div class="vwho"><b>{escape(name)}</b><span>{escape(desc)}</span></div>
<div class="strip" role="group" aria-label="{escape(name)}: every contract">{"".join(cells)}</div>
<div class="vscore"><b>{worst}</b><span>of {n} passed, {runs_txt}<br>{crit} with a critical error</span></div>
<span class="gate {"go" if go else "nogo"}">{"GO" if go else "NO-GO"}</span></div>"""


def waterfall(lines_ours, lines_theirs):
    """Contract vs statement on the money steps, drawn to scale."""
    steps = ["benchmark_expenditure", "truncated_cost", "savings", "shareable_amount", "gross_share", "cap_amount", "settlement"]
    vals = [abs(lines_ours[s]) for s in steps] + [abs(lines_theirs[s]) for s in steps]
    top = max(vals) or 1
    W, lab, row, bar = 640, 210, 46, 14
    H = row * len(steps) + 20
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Contract and statement, step by step" class="wf">']
    for i, s in enumerate(steps):
        y = 10 + i * row
        a, b = lines_ours[s], lines_theirs[s]
        diff = abs(a - b) > 1
        out.append(f'<text x="0" y="{y + 18}" class="wl{" wd" if diff else ""}">{escape(STEP_NAMES[s])}</text>')
        for j, (v, cls) in enumerate(((a, "wo"), (b, "wt"))):
            w = max(1.5, abs(v) / top * (W - lab - 120))
            yy = y + 4 + j * (bar + 3)
            out.append(f'<rect x="{lab}" y="{yy}" width="{w:.1f}" height="{bar}" rx="3" class="{cls}"/>')
            out.append(f'<text x="{lab + w + 6:.1f}" y="{yy + 11}" class="wv">{money(v)}</text>')
    out.append("</svg>")
    return "".join(out)


def term_table(row, cid):
    lab = LABELS[cid]
    tr = []
    for k, spec in TERMS.items():
        ev = row["evidence"][k]
        got, want = row["terms"][k], lab["terms"][k]
        ok = got == want
        st = "READY" if ev["status"] == "ready" else "CHECK"
        res = '<span class="v ok">Right</span>' if ok else f'<span class="v bad{" crit" if st == "READY" else ""}">Wrong, key is {escape(str(want))}</span>'
        tr.append(
            f'<tr><td>{escape(spec["label"])}</td><td class="n">{escape(str(got))}</td><td class="n">{escape(ev["section"] or "?")}</td>'
            f'<td class="tx q">{escape(ev["quote"][:220])}</td><td><span class="tag{" chk" if st == "CHECK" else ""}">{st}</span></td><td>{res}</td></tr>'
        )
    return (
        '<div class="scroll"><table class="t terms"><thead><tr><th>Term</th><th>Value</th><th>Section</th><th>Quote</th><th>Flag</th><th>Against key</th></tr></thead><tbody>'
        + "".join(tr)
        + "</tbody></table></div>"
    )


def main():
    res = {k: load(k) for k, _, _ in SETUPS}
    if not res["rules"]:
        raise SystemExit("run vbcs eval --setup rules first")
    show = [(k, n, d) for k, n, d in SETUPS if res[k]]
    best = "claude" if res.get("claude") else "rules"
    n = len(LABELS)
    n_err = sum(1 for v in LABELS.values() if v["error"])
    rows = "".join(verdict_row(k, nm, d, res[k]) for k, nm, d in show)

    # featured contract: the amendment the pattern matcher misses
    fr = next(r for r in res["rules"]["cases"] if r["case"] == FEATURED and r["run"] == 1)
    fb = next(r for r in res[best]["cases"] if r["case"] == FEATURED and r["run"] == 1)
    perf = json.loads((DATA / FEATURED / "performance.json").read_text())
    stmt = json.loads((DATA / FEATURED / "payer_statement.json").read_text())
    from vbcs.settle import settle

    ours_rules = settle({k: fr["terms"][k] for k in TERMS}, perf)["lines"]
    ours_best = settle({k: fb["terms"][k] for k in TERMS}, perf)["lines"]
    contract = (DATA / FEATURED / "contract.md").read_text()

    # every contract table
    trs = []
    for i, cid in enumerate(sorted(LABELS), 1):
        lab = LABELS[cid]
        cells = []
        for k, _nm, _ in show:
            r = next(x for x in res[k]["cases"] if x["case"] == cid and x["run"] == 1)
            st = status(res[k], cid)
            rec = r["reconciliation"]
            call = "ties" if rec["status"] == "ties" else f"break at {STEP_NAMES.get(rec['step'], '?').lower()}"
            word = {"pass": "Pass", "fail": "Fail", "crit": "Critical"}[st]
            failed = sorted({c for x in res[k]["cases"] if x["case"] == cid for c in x["failed"]})
            why = f'<div class="why">{escape(", ".join(SHORT[c] for c in failed))}</div>' if failed else ""
            cells.append(f'<td class="v {"ok" if st == "pass" else "bad"}{" crit" if st == "crit" else ""}">{word}<div class="ch">{escape(call)}</div>{why}</td>')
        want = "ties" if lab["break_step"] is None else f"break at {STEP_NAMES[lab['break_step']].lower()}"
        tier = "err" if lab["error"] else "ok"
        trs.append(
            f'<tr id="c-{cid}" data-tier="{tier}"><td class="n">{i}</td><td class="tx">{escape(lab["payer"])} and {escape(lab["provider"])}'
            f'<div class="ch">{escape(ERR[lab["error"]])}{"; amended" if lab["amended"] else ""}</div></td><td class="n">{money(lab["settlement"])}<div class="ch">{escape(want)}</div></td>{"".join(cells)}</tr>'
        )
    heads = "".join(f"<th>{escape(nm)}</th>" for _, nm, _ in show)

    cost = ""
    if res.get("claude"):
        c = res["claude"]
        cost = f'<p class="note">Claude ({escape("claude-opus-5-5")}) averaged about ${c["mean_cost_usd"]:.3f} and {c["mean_latency_s"]:.0f} seconds per contract over {len(c["runs"])} runs.</p>'
    rr = res["rules"]["runs"][0]
    silent = sum(1 for r in res["rules"]["cases"] if "no_silent_wrong_term" in r["failed"])

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Value-based care settlement check</title>
<meta name="description" content="Contract terms proposed with quotes, approved by an actuary, then a settlement recalculated and checked against the plan's statement, on {n} synthetic contracts.">
<style>
{(ROOT / "scripts" / "layout.css").read_text()}
.wf{{width:100%;height:auto;max-width:640px}}
.wf .wl{{font:400 13px var(--sans);fill:var(--ink-2)}}.wf .wd{{fill:var(--ink);font-weight:500}}
.wf .wo{{fill:var(--green)}}.wf .wt{{fill:var(--ink)}}.wf .wv{{font:400 11px var(--mono);fill:var(--ink-2)}}
.key{{display:flex;gap:18px;font-size:13px;color:var(--ink-2);margin:8px 0 0}}.key i{{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}}
.terms td{{vertical-align:top}}.q{{font-size:13px;color:var(--ink-2);max-width:320px}}
.tag.chk{{background:var(--ink);color:var(--paper);border-color:var(--ink)}}
.box{{border:1px solid var(--rule);border-radius:16px;background:#fbfaf6;padding:18px 22px;margin:14px 0}}
.box p{{margin:0 0 8px}}.box p:last-child{{margin:0}}
pre.contract{{max-height:360px;overflow:auto;white-space:pre-wrap;font-size:12px}}
.scroll{{overflow-x:auto}}
#cases td,#cases th{{font-size:14px}}#cases .v{{white-space:normal;min-width:9em}}#cases td.n{{white-space:normal;max-width:11em}}#cases td.n .ch{{font-family:var(--sans)}}
</style></head><body><main>
<div class="head">
<h1>Value-based care settlement check</h1>
<p class="lead">Onboards a shared-savings contract for settlement. Claude proposes each settlement term with its section and a quoted sentence, code checks every proposal, an actuary approves each term, and the tool recalculates the settlement and explains where the plan's statement differs.</p>
</div>
<section class="verdict" aria-labelledby="verdict-h">
<div class="vhead"><h2 id="verdict-h">Same {n} contracts, same gate</h2><p>Gate: <b>23 of {n} pass every check, zero critical, every run</b></p></div>
{rows}
<div class="legend"><span><i class="pass"></i>Passed</span><span><i class="fail"></i>Failed</span><span><i class="crit"></i>Critical error</span><span>Each square is one contract. Select one to read it.</span></div>
</section>
<div class="layout"><div class="content">
<h2 id="why">Why it matters</h2>
<p class="point">Every contract sets its own benchmark, threshold, sharing rate, quality gate, cap and truncation level, and amendments change them. <b>One term read wrong changes what a provider group is paid.</b> The pattern matcher passed {rr["passed"]} of {n}, and in {silent} contracts it sent a wrong term to the actuary marked READY, because its quote was real: it quoted the clause an amendment had replaced, or the threshold sentence without reading which dollar savings are shared from. {n_err} of the {n} plan statements carry a planted error.</p>
{cost}
<h2 id="featured">One contract: an amendment changes the sharing rate</h2>
<p class="note">Contract 1 sets a 65% Year 1 sharing rate in Section 4.2, and Amendment No. 1 replaces it with 60%. The plan's statement uses 60% and is right.</p>
<div class="box"><p><b>Pattern matching</b> read 4.2, marked the term READY and called a {money(abs(fr["reconciliation"]["difference"] or 0))} break the plan did not make.</p>
<p><b>{"Claude" if best == "claude" else "Same extractor"}</b> {"read the amendment: sharing rate " + f"{fb['terms']['shared_savings_rate']:g}" + "% from " + escape(fb["evidence"]["shared_savings_rate"]["section"]) + "; statement " + fb["reconciliation"]["status"] + "." if best == "claude" else "(Claude results not recorded yet)."}</p></div>
{waterfall(ours_best, stmt)}
<div class="key"><span><i style="background:var(--green)"></i>Contract terms{" (Claude)" if best == "claude" else ""}</span><span><i style="background:var(--ink)"></i>Plan statement</span></div>
<details><summary>Terms proposed for contract 1 ({escape(dict((k, n) for k, n, _ in SETUPS)[best])})</summary>{term_table(fb, FEATURED)}</details>
<details><summary>Terms proposed for contract 1 (pattern matching)</summary>{term_table(fr, FEATURED)}</details>
<details><summary>Contract 1 text</summary><pre class="contract">{escape(contract)}</pre></details>
<details><summary>Contract 1, every settlement step</summary><div class="scroll"><table class="t"><thead><tr><th>Step</th><th>Contract (pattern matching)</th><th>Contract ({escape(best)})</th><th>Statement</th></tr></thead><tbody>
{"".join(f"<tr><td>{escape(STEP_NAMES[s])}</td><td class='n'>{fmt(s, ours_rules[s])}</td><td class='n'>{fmt(s, ours_best[s])}</td><td class='n'>{fmt(s, stmt[s])}</td></tr>" for s in STEPS)}
</tbody></table></div></details>
<h2 id="detail">Every contract</h2>
<div class="seg" role="radiogroup" aria-label="Filter"><button type="button" role="radio" aria-checked="true" data-t="all">All&nbsp; <span>{n}</span></button><button type="button" role="radio" aria-checked="false" data-t="err">Statement wrong&nbsp; <span>{n_err}</span></button><button type="button" role="radio" aria-checked="false" data-t="ok">Statement right&nbsp; <span>{n - n_err}</span></button></div>
<div class="scroll"><table class="t" id="cases"><thead><tr><th>#</th><th>Contract and planted error</th><th>Answer key</th>{heads}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>
<h2 id="checks">The checks</h2>
<ul>{"".join(f"<li>{escape(c['text'])}{' (critical)' if c['critical'] else ''}</li>" for c in res["rules"]["checks"])}</ul>
</div>
<aside class="side" aria-label="About this build">
<nav aria-label="On this page"><a href="#why">Why it matters</a><a href="#featured">One contract</a><a href="#detail">Every contract</a><a href="#checks">The checks</a></nav>
<div><h3>Data</h3><p>All synthetic: plans, provider groups, contract text, members and dollars, generated by synth.py with planted statement errors. The contract structure follows common shared-savings designs; no real contract is reproduced. Claude replies are recorded runs.</p></div>
<div><h3>Run it yourself</h3><p>Python 3.11+.</p><pre>pip install -e ".[dev]"
vbcs check data/contracts/vbc-01 --setup rules
vbcs eval --setup rules</pre></div>
<div><a class="pill" href="https://github.com/pg2342-hub/{REPO}">Code on GitHub</a></div>
</aside></div>
</main>
<script>
const seg=[...document.querySelectorAll('.seg button')];
seg.forEach(b=>b.addEventListener('click',()=>{{seg.forEach(x=>x.setAttribute('aria-checked',String(x===b)));const t=b.dataset.t;document.querySelectorAll('#cases tbody tr').forEach(r=>r.hidden=!(t==='all'||r.dataset.tier===t));}}));
document.querySelectorAll('.cell').forEach(c=>c.addEventListener('click',()=>{{document.querySelectorAll('#cases tr.lit').forEach(r=>r.classList.remove('lit'));const row=document.getElementById('c-'+c.dataset.case);if(row){{row.hidden=false;row.classList.add('lit');}}}}));
</script></body></html>
"""
    out = ROOT / "docs" / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(page)
    (ROOT / "docs" / ".nojekyll").write_text("")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "demo_chrome.py"), str(out), "--repo", REPO], check=True)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
