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


def _record_v3(args) -> int:
    """Record the v3 conditions, or with --plan only count what that would need."""
    import yaml

    from . import v2, v3
    from .experiment import Lab
    from .models import DEFAULT_BASE_URL, CacheMiss, Models

    spec_text = args.acceptance_v3.read_text("utf-8")
    refusal = (
        None
        if args.plan
        else v3.recording_refusal(args.split, spec_text, v3.recorded_v3_splits(args.cache))
    )
    if refusal:
        print(f"refusing to record: {refusal}", file=sys.stderr)
        return 1
    spec = yaml.safe_load(spec_text)
    judge_rule = yaml.safe_load(args.acceptance_v2.read_text("utf-8"))["judge_validity"]
    record = not args.plan
    models = Models.open(args.cache, record=record, base_url=args.base_url or DEFAULT_BASE_URL,
                         api_key_env=args.api_key_env)  # fmt: skip
    try:
        lab = Lab(args.data, args.acceptance, split=args.split, models=models)
        if args.plan:
            print(json.dumps(v3.plan_v3(lab, models), indent=1, sort_keys=True))
            return 0
        jv = v2.judge_validation(v3.replay_view(models), judge_rule)
        results = v3.evaluate_v3(lab, models, spec, judge_valid=bool(jv.get("valid")))
    except (SealError, CacheMiss) as e:
        print(f"refusing to run: {e}", file=sys.stderr)
        return 1
    v3.mark_recorded_v3(args.cache, args.split, models)
    print(f"recorded v3: {models.embeddings.misses} embeddings, {models.generations.misses} "
          f"generations, {models.judgements.misses} judgements added to the cache")  # fmt: skip
    _dump(args.out / "v3.json", results)
    print(f"wrote {args.out / 'v3.json'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gqlab", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="generate world, corpus and question splits")
    b.add_argument("--seed", type=int, default=0)
    b.add_argument("--out", type=Path, default=Path("data"))

    r = sub.add_parser("run", help="run all arms (model-backed arms replay from the cache)")
    r.add_argument("--data", type=Path, default=Path("data"))
    r.add_argument("--acceptance", type=Path, default=Path("acceptance.yaml"))
    r.add_argument("--acceptance-v2", type=Path, default=Path("acceptance-v2.yaml"))
    r.add_argument("--acceptance-v3", type=Path, default=Path("acceptance-v3.yaml"))
    r.add_argument("--cache", type=Path, default=Path("cache"))
    r.add_argument("--split", choices=["test", "dev"], default="test")
    r.add_argument("--out", type=Path, default=Path("results"))

    rec = sub.add_parser("record", help="call the models and add their responses to the cache")
    rec.add_argument("--split", choices=["test", "dev"], required=True)
    rec.add_argument("--data", type=Path, default=Path("data"))
    rec.add_argument("--acceptance", type=Path, default=Path("acceptance.yaml"))
    rec.add_argument("--acceptance-v2", type=Path, default=Path("acceptance-v2.yaml"))
    rec.add_argument("--acceptance-v3", type=Path, default=Path("acceptance-v3.yaml"))
    rec.add_argument(
        "--study",
        choices=["v2", "v3"],
        default="v2",
        help="v3 records the prompt-injection conditions (clean replies are never re-recorded)",
    )
    rec.add_argument(
        "--plan",
        action="store_true",
        help="with --study v3: print what a recording would need, call nothing",
    )
    rec.add_argument("--cache", type=Path, default=Path("cache"))
    rec.add_argument("--base-url", default=None, help="OpenAI-compatible endpoint")
    rec.add_argument("--api-key-env", default=None, help="environment variable holding a key")
    rec.add_argument("--out", type=Path, default=Path("record-out"))

    rep = sub.add_parser(
        "report", help="render RESULTS.md and the generated blocks of the README and methodology"
    )
    rep.add_argument("--results", type=Path, default=Path("results/results.json"))
    rep.add_argument("--readme", type=Path, default=Path("README.md"))
    rep.add_argument("--methodology", type=Path, default=Path("docs/METHODOLOGY.md"))
    rep.add_argument("--check", action="store_true", help="fail if anything would change")

    sl = sub.add_parser("sample-labels", help="build the leak-judge validation sample (dev split)")
    sl.add_argument("--data", type=Path, default=Path("data"))
    sl.add_argument("--acceptance", type=Path, default=Path("acceptance.yaml"))
    sl.add_argument("--acceptance-v2", type=Path, default=Path("acceptance-v2.yaml"))
    sl.add_argument("--cache", type=Path, default=Path("cache"))
    sl.add_argument("--base-url", default=None, help="OpenAI-compatible endpoint (to judge probes)")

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

    if args.cmd == "record" and args.study == "v3":
        return _record_v3(args)

    if args.cmd in ("run", "record"):
        from .experiment import run
        from .models import DEFAULT_BASE_URL, Models, mark_recorded, recorded_splits

        record = args.cmd == "record"
        models = None
        if record:
            models = Models.open(args.cache, record=True,
                                 base_url=args.base_url or DEFAULT_BASE_URL,
                                 api_key_env=args.api_key_env)  # fmt: skip
        elif args.split in recorded_splits(args.cache) and args.acceptance_v2.exists():
            models = Models.open(args.cache)
        try:
            results, latency = run(
                args.data, args.acceptance, heldout=args.split == "test", split=args.split,
                models=models, acceptance_v2=args.acceptance_v2 if models else None,
                acceptance_v3=None if record or not models else args.acceptance_v3,
            )  # fmt: skip
        except SealError as e:
            print(f"refusing to run: {e}", file=sys.stderr)
            return 1
        if record:
            mark_recorded(args.cache, args.split, models)
            print(f"recorded: {models.embeddings.misses} embeddings, "
                  f"{models.generations.misses} generations, {models.judgements.misses} "
                  "judgements added to the cache")  # fmt: skip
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
        targets = [
            (args.readme, report_mod.README_BLOCKS),
            (args.methodology, report_mod.METHODOLOGY_BLOCKS),
        ]
        if args.check:
            stale = [str(md_path)] if md != old_md else []
            for path, names in targets:
                text = path.read_text("utf-8")
                if report_mod.render(text, results, names) != text:
                    stale.append(str(path))
            if stale:
                print("out of date with results.json: " + ", ".join(stale), file=sys.stderr)
                return 1
            print("RESULTS.md, README and methodology match results.json")
            return 0
        md_path.write_text(md, encoding="utf-8", newline="\n")
        for path, names in targets:
            report_mod.update(path, results, names)
        print(f"wrote {md_path}; updated {', '.join(str(p) for p, _ in targets)}")
        return 0

    if args.cmd == "sample-labels":
        from . import validation as val
        from .experiment import run
        from .llm import LeakJudge
        from .models import DEFAULT_BASE_URL, Models

        replay = Models.open(args.cache)
        extras: dict = {}
        run(args.data, args.acceptance, heldout=False, split="dev", models=replay,
            acceptance_v2=args.acceptance_v2, extras=extras)  # fmt: skip
        items, key = val.build_sample(extras["lab"], extras["judged"])
        val.write_jsonl(val.SAMPLE, items)
        val.write_jsonl(val.KEY, key)
        live = Models.open(args.cache, record=True, base_url=args.base_url or DEFAULT_BASE_URL)
        val.judge_items(items, LeakJudge(live.judgements, live.judge_model))
        val.write_label_page(items, Path("validation/label.html"))
        print(f"wrote {len(items)} items to {val.SAMPLE}; {live.judgements.misses} new judgements")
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
