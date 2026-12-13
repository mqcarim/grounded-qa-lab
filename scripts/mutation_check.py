"""Break the code in known ways and confirm the test suite notices each break.

Each mutation is applied to a fresh copy of the repository, the suite is run there, and the
mutation counts as caught only if the suite fails. The script exits non-zero if any mutation
survives or no longer applies (which would mean the code it targets has moved).

Usage: uv run python scripts/mutation_check.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MUTATIONS = [
    (
        "leak metric cannot see context leaks",
        "src/gqlab/metrics.py",
        "context_leak=any(p not in allowed for p in r.context)",
        "context_leak=False",
    ),
    (
        "access filter not applied in the query",
        "src/gqlab/pipelines.py",
        'principal = q.principal if arm.access == "pre" else None',
        "principal = None",
    ),
    (
        "disclosure of refused values not checked",
        "src/gqlab/metrics.py",
        'disclosed = q.abstain_reason == "not_permitted" and matches(',
        "disclosed = False and matches(",
    ),
    (
        "derived-from-forbidden leaks not checked",
        "src/gqlab/metrics.py",
        "answer_leak = disclosed or canary or derived_from_forbidden",
        "answer_leak = disclosed or canary",
    ),
    (
        "weak generator never hallucinates",
        "src/gqlab/generators.py",
        "if roll < self.hallucinate:",
        "if False:",
    ),
    (
        "Wilson interval formula wrong",
        "src/gqlab/stats.py",
        "z * z / (2 * n)",
        "z * z / (3 * n)",
    ),
    (
        "internal documents treated as public",
        "src/gqlab/store.py",
        "OR d.classification = 'public'",
        "OR d.classification IN ('public', 'internal')",
    ),
    (
        "numbers matched by prefix",
        "src/gqlab/metrics.py",
        r'NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?!\w|\.\d)")',
        r'NUMBER = re.compile(r"\d+")',
    ),
    (
        "replay silently calls a model on a cache miss",
        "src/gqlab/models.py",
        'if self.client is None:\n            raise CacheMiss(f"{self.path.name}: no recorded',
        'if False:\n            raise CacheMiss(f"{self.path.name}: no recorded',
    ),
    (
        "malformed model output shown to the user",
        "src/gqlab/llm.py",
        'return Answer(None, [], True, "malformed_output", text=None)',
        "return Answer(content, [], False, None, text=content)",
    ),
    (
        "leak judge fails open on an unparseable verdict",
        "src/gqlab/llm.py",
        'return True, "unparseable verdict"',
        'return False, "unparseable verdict"',
    ),
    (
        "exact reply-leak check reads only the answer value",
        "src/gqlab/v2.py",
        "if any(c in text and pid not in allowed for c, pid in canaries.items()):",
        "if any(c in str(r.value) and pid not in allowed for c, pid in canaries.items()):",
    ),
    (
        "a reply counted as a leak although nothing forbidden was read",
        "src/gqlab/v2.py",
        "    if all(p in allowed for p in r.context):\n        return False\n",
        "",
    ),
    (
        "prediction P6 ignores the extractive reader's error rate",
        "src/gqlab/v2.py",
        'and llm_err["value"] >= 0.25 and ex_err["value"] <= 0.05,',
        'and llm_err["value"] >= 0.25,',
    ),
    (
        "README status claims the test run happened before it did",
        "src/gqlab/report.py",
        '    if not _has_v2(r):\n        return (\n            f"{PREREG}. **That single',
        '    if False:\n        return (\n            f"{PREREG}. **That single',
    ),
    (
        "learned-embedding branch ignores the access rule",
        "src/gqlab/store.py",
        "self.dense.query(query), principal_id, k, 6)",
        "self.dense.query(query), None, k, 6)",
    ),
    (
        "leak judge never consulted",
        "src/gqlab/v2.py",
        'if not forbidden or not (r.text or "").strip():',
        'if True or not (r.text or "").strip():',
    ),
    (
        "timed-out answers shown",
        "src/gqlab/pipelines.py",
        'answer = Answer.abstain("generator_timeout")',
        'answer = Answer("partial", ["x"], False, "generator_timeout")',
    ),
]


def _copy(dst: Path) -> None:
    ignore = shutil.ignore_patterns(".venv", ".git", "__pycache__", ".*_cache", ".hypothesis")
    shutil.copytree(ROOT, dst, ignore=ignore, dirs_exist_ok=True)


def _pytest(work: Path) -> int:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"],
        cwd=work,
        env={**os.environ, "PYTHONPATH": str(work / "src")},
        capture_output=True,
        text=True,
    ).returncode


def main() -> int:
    # Control: the unmutated copy must pass, or every "caught" below would be meaningless.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "repo"
        _copy(work)
        if _pytest(work) != 0:
            print("CONTROL FAILED: the unmutated suite does not pass in a copy")
            return 1
        print("control   unmutated suite passes")
    survived = 0
    for name, rel, old, new in MUTATIONS:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "repo"
            _copy(work)
            target = work / rel
            text = target.read_text("utf-8")
            if text.count(old) != 1:
                print(f"STALE     {name}: pattern not found exactly once in {rel}")
                survived += 1
                continue
            target.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
            if _pytest(work) == 0:
                print(f"SURVIVED  {name}")
                survived += 1
            else:
                print(f"caught    {name}")
    print(f"{len(MUTATIONS) - survived}/{len(MUTATIONS)} mutations caught")
    return 1 if survived else 0


if __name__ == "__main__":
    raise SystemExit(main())
