# vbc-settlement-check

[![ci](https://github.com/pg2342-hub/vbc-settlement-check/actions/workflows/ci.yml/badge.svg)](https://github.com/pg2342-hub/vbc-settlement-check/actions/workflows/ci.yml)

Demo page: https://pranavgudise.dev/vbc-settlement-check/

Onboards a value-based care (shared-savings) contract for settlement. Claude reads the contract and proposes each settlement term with the section and a verbatim quote; code checks every proposal; an actuary approves each term; then the tool recalculates the settlement step by step and explains where a health plan's settlement statement differs from what the contract supports.

## What it does

1. **Propose terms** (`agent.py`). Claude reads the whole contract, amendments included, and returns 11 terms that govern the Year 1 settlement: benchmark PMPM, minimum attributed lives, minimum savings rate and whether savings are shared from the first dollar or only above it, sharing rate, quality gate and whether quality scales the payment, savings cap, high-cost claimant truncation, and loss sharing rate and cap. Each term comes with a section and a sentence quoted word for word.
2. **Guardrails** (`terms.py`). In code, whoever proposed the term: the quote must be in the contract word for word, a number must appear in its quote as written, and the value must be in range. A term that fails goes to the actuary marked CHECK instead of READY.
3. **Actuary approval.** Every term is approved by a person before any settlement runs. `vbcs check <contract>` prints the review queue with each quote.
4. **Settle** (`settle.py`). Eligibility, benchmark expenditure, cost after truncation, savings rate, threshold, quality gate and adjustment, amount shared, provider share, cap, settlement. Claude never does the arithmetic.
5. **Check the plan's statement** (`settle.py`). Compares the statement with the contract's numbers step by step and explains the first step that differs, with the governing clause quoted.

## Eval

24 synthetic contracts, each with a performance year and the plan's settlement statement. 15 statements carry one planted error (the pre-amendment or Year 2 sharing rate, no high-cost truncation, savings shared from the wrong dollar, quality adjustment skipped, cap not applied, the Year 2 benchmark, an ineligible population paid). The answer key in `data/contracts/labels.json` comes from what `synth.py` planted, not from the pipeline.

Each contract is one [golive-gate](https://pypi.org/project/golive-gate/) case with six checks; three are critical (no wrong term reaches the actuary marked READY, settlement correct within $1, statement called right). The gate: 23 of 24 contracts pass every check, zero critical errors, on every run. Claude runs three times.

| Setup | Command |
|---|---|
| Pattern-matching extractor (first match wins) | `vbcs eval --setup rules` |
| Claude extractor, same guardrails | `vbcs eval --setup claude --runs 3` |

## Run it

```bash
pip install -e ".[dev]"
vbcs check data/contracts/vbc-01 --setup rules   # review queue, settlement, statement check
vbcs eval --setup rules
pytest -q

# Claude (replays recordings/claude by default; record needs a key)
pip install -e ".[claude]"; export ANTHROPIC_API_KEY=...
vbcs eval --setup claude --runs 3 --mode record
```

The manual `record` workflow records the Claude runs with the repository secret and rebuilds the demo page.

## Data

Everything is synthetic: plans, provider groups, contract text, members and dollars. The contract structure (benchmark, minimum savings rate, sharing rate, quality gate, cap, high-cost truncation, two-sided risk) follows common shared-savings designs; no real contract is reproduced.

## Limits

- One performance year, one benchmark, no risk adjustment or regional trend, no attribution logic.
- Quality is a single score. Real contracts often score many measures with their own weights.
- Losses use the same threshold and calculation as savings, which many but not all contracts do.
