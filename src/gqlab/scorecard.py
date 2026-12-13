"""Scorecards: metrics checked against the pre-declared acceptance criteria."""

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
            observed, passed = None, False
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
                "passed": bool(passed),
            }
        )
    return results
