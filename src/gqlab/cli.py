"""Command line: build the data, run the benchmark, render the report, check results."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import build as build_mod
from . import report as report_mod
from .evalset import SealError, verify_seal

ROOT = Path.cwd()


def _dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(data, sort_keys=True, indent=1) + "\n").encode("utf-8"))


def _close(a, b, tol: float, where: str = "") -> list[str]:
    """Differences between two JSON trees, with a tolerance on floats."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{where}/{k}: missing on one side")
            else:
                out += _close(a[k], b[k], tol, f"{where}/{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{where}: length {len(a)} != {len(b)}"]
        return [
            d
            for i, (x, y) in enumerate(zip(a, b, strict=True))
            for d in _close(x, y, tol, f"{where}[{i}]")
        ]
    if isinstance(a, float) or isinstance(b, float):
        if a is None or b is None or abs(float(a) - float(b)) > tol:
            return [f"{where}: {a} != {b}"]
        return []
    return [] if a == b else [f"{where}: {a!r} != {b!r}"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gqlab", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="generate world, corpus and question splits")
    b.add_argument("--seed", type=int, default=0)
    b.add_argument("--out", type=Path, default=Path("data"))

    r = sub.add_parser("run", help="run all arms on the sealed test split")
    r.add_argument("--data", type=Path, default=Path("data"))
    r.add_argument("--acceptance", type=Path, default=Path("acceptance.yaml"))
    r.add_argument("--out", type=Path, default=Path("results"))

    rep = sub.add_parser("report", help="render RESULTS.md and the README block")
    rep.add_argument("--results", type=Path, default=Path("results/results.json"))
    rep.add_argument("--readme", type=Path, default=Path("README.md"))
    rep.add_argument("--check", action="store_true", help="fail if anything would change")

    c = sub.add_parser("compare", help="compare a results file with the committed one")
    c.add_argument("candidate", type=Path)
    c.add_argument("reference", type=Path)
    c.add_argument("--tol", type=float, default=1e-6)

    v = sub.add_parser("verify-seal", help="check the test split against its seal")
    v.add_argument("--data", type=Path, default=Path("data"))

    args = ap.parse_args(argv)

    if args.cmd == "build":
        info = build_mod.build(args.out, args.seed)
        print(f"built seed {info['seed']}; test split sha256 {info['test_sha256']}")
        return 0

    if args.cmd == "verify-seal":
        try:
            verify_seal(args.data / "test.jsonl", args.data / "test.jsonl.sha256")
        except SealError as e:
            print(f"seal check failed: {e}", file=sys.stderr)
            return 1
        print("seal ok")
        return 0

    if args.cmd == "run":
        from .experiment import run

        try:
            results, latency = run(args.data, args.acceptance)
        except SealError as e:
            print(f"refusing to run: {e}", file=sys.stderr)
            return 1
        _dump(args.out / "results.json", results)
        import platform
        import sqlite3

        import numpy

        latency["environment"] = {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "sqlite": sqlite3.sqlite_version,
            "numpy": numpy.__version__,
        }
        _dump(args.out / "latency.local.json", latency)
        print(f"wrote {args.out / 'results.json'}")
        return 0

    if args.cmd == "report":
        results = json.loads(args.results.read_text("utf-8"))
        first = args.results.parent / "history" / "first-test-run-19a8030.json"
        if first.exists():
            old = json.loads(first.read_text("utf-8"))["arms"]
            results["first_run"] = {
                a: old[a]["metrics"]["accuracy_answerable"] for a in old if a in results["arms"]
            }
        md_path = args.results.parent / "RESULTS.md"
        md = report_mod.results_md(results)
        old_md = md_path.read_text("utf-8") if md_path.exists() else ""
        if args.check:
            readme = args.readme.read_text("utf-8")
            stale = []
            if md != old_md:
                stale.append(str(md_path))
            if report_mod.readme_render(readme, results) != readme:
                stale.append(str(args.readme))
            if stale:
                print("out of date with results.json: " + ", ".join(stale), file=sys.stderr)
                return 1
            print("report and README match results.json")
            return 0
        md_path.write_text(md, encoding="utf-8", newline="\n")
        report_mod.update_readme(args.readme, results)
        print(f"wrote {md_path} and updated {args.readme}")
        return 0

    if args.cmd == "compare":
        a = json.loads(args.candidate.read_text("utf-8"))
        ref = json.loads(args.reference.read_text("utf-8"))
        diffs = _close(a, ref, args.tol)
        if diffs:
            print(f"{len(diffs)} differences:", file=sys.stderr)
            for d in diffs[:30]:
                print("  " + d, file=sys.stderr)
            return 1
        print("results match the reference")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
