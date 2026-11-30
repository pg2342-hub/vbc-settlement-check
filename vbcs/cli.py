"""Command line: vbcs synth | check | eval."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import review
from .evals import DATA, run, summarize
from .pipeline import SETUPS, load
from .pipeline import run as run_case
from .synth import write

RESULTS = Path(__file__).resolve().parent.parent / "results"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="vbcs")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("synth", help="write the synthetic contracts, results, statements and labels")
    s.add_argument("--out", type=Path, default=DATA)
    c = sub.add_parser("check", help="onboard one contract: term review queue, settlement and statement check")
    c.add_argument("folder", type=Path)
    c.add_argument("--setup", choices=SETUPS, default="claude")
    c.add_argument("--mode", choices=["replay", "record", "live"], default="replay")
    c.add_argument("--json", action="store_true")
    e = sub.add_parser("eval", help="run the 24-contract eval for one setup")
    e.add_argument("--setup", choices=SETUPS, default="claude")
    e.add_argument("--runs", type=int, default=1)
    e.add_argument("--mode", choices=["replay", "record", "live"], default="replay")
    a = p.parse_args(argv)

    if a.cmd == "synth":
        write(a.out)
        print(f"wrote {a.out}")
        return 0
    if a.cmd == "check":
        case = load(a.folder)
        out = run_case(case, setup=a.setup, mode=a.mode)
        print(json.dumps(out, indent=1) if a.json else review.render(case, out))
        return 0
    if a.cmd == "eval":
        result, gate = run(a.setup, runs=a.runs, mode=a.mode)
        summary = summarize(a.setup, result, gate)
        RESULTS.mkdir(exist_ok=True)
        (RESULTS / f"{a.setup}.json").write_text(json.dumps(summary, indent=1) + "\n")
        for r in summary["runs"]:
            print(f"{a.setup} run {r['run']}: {r['passed']} of {r['total']} passed, {r['critical']} critical failures")
        print(f"gate: {gate.decision.upper()}")
        errors = [c for c in summary["cases"] if c.get("error")]
        if errors:
            print(f"{len(errors)} cases raised errors, first: {errors[0]['error']}", file=sys.stderr)
            return 2
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
