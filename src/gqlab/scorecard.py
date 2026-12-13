"""Scorecards: metrics checked against the acceptance criteria.

Criteria are judged on 95% Wilson bounds, as declared. A criterion whose metric has no
observations (for example the wrong-answer rate of a system that never answers) is neither passed
nor failed; its result is None.
"""

from __future__ import annotations

from pathlib import Path

import yaml


def load_acceptance(path: Path) -> dict:
    return yaml.safe_load(path.read_text("utf-8"))


def check(metrics: dict, criteria: list[dict]) -> list[dict]:
    results = []
    for c in criteria:
        m = metrics[c["metric"]]
        rule, t = c["rule"], c["threshold"]
        if m.get("n", 0) == 0:
            observed, passed = None, None  # nothing to judge: neither pass nor fail
        elif rule == "ci_low_at_least":
            observed, passed = m["ci_low"], m["ci_low"] >= t
        elif rule == "ci_high_at_most":
            observed, passed = m["ci_high"], m["ci_high"] <= t
        elif rule == "count_at_most":
            observed, passed = m["k"], m["k"] <= t
        else:
            raise ValueError(f"unknown rule {rule}")
        results.append(
            {
                "id": c["id"],
                "dimension": c["dimension"],
                "metric": c["metric"],
                "rule": rule,
                "threshold": t,
                "observed": observed,
                "passed": None if passed is None else bool(passed),
                "post_hoc": bool(c.get("post_hoc", False)),
            }
        )
    return results
