"""Small, tested statistics: Wilson intervals, exact McNemar, Holm, paired bootstrap."""

from __future__ import annotations

import math

import numpy as np
from scipy.stats import binomtest, norm


def wilson(k: int, n: int, confidence: float = 0.95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion (Wilson 1927)."""
    if n == 0:
        return (0.0, 1.0)
    z = norm.ppf(1 - (1 - confidence) / 2)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def mcnemar_exact(a_correct: list[bool], b_correct: list[bool]) -> dict:
    """Two-sided exact McNemar test on paired outcomes (McNemar 1947).

    Only discordant pairs carry information: b = A right and B wrong, c = A wrong and B right.
    Under the null each discordant pair is a fair coin.
    """
    if len(a_correct) != len(b_correct):
        raise ValueError("paired outcomes must have equal length")
    b = sum(1 for x, y in zip(a_correct, b_correct, strict=True) if x and not y)
    c = sum(1 for x, y in zip(a_correct, b_correct, strict=True) if y and not x)
    p = 1.0 if b + c == 0 else float(binomtest(b, b + c, 0.5).pvalue)
    return {"a_only": b, "b_only": c, "p_value": p}


def holm(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values (Holm 1979), returned in input order."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted


def paired_bootstrap(
    a: list[float], b: list[float], n_resamples: int = 2000, seed: int = 0
) -> tuple[float, float, float]:
    """Mean of (b - a) with a percentile bootstrap 95% interval over paired items."""
    x = np.asarray(b, dtype=float) - np.asarray(a, dtype=float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(x), size=(n_resamples, len(x)))
    means = x[idx].mean(axis=1)
    return float(x.mean()), float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def _clusters(values: list[float], clusters: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Per-cluster sums and sizes, in a stable cluster order."""
    order = sorted(set(clusters))
    index = {c: i for i, c in enumerate(order)}
    sums = np.zeros(len(order))
    sizes = np.zeros(len(order))
    for v, c in zip(values, clusters, strict=True):
        sums[index[c]] += v
        sizes[index[c]] += 1
    return sums, sizes


def cluster_bootstrap_ci(
    values: list[float], clusters: list[str], n_resamples: int = 4000, seed: int = 0
) -> tuple[float, float]:
    """Percentile 95% interval for a mean when items come in correlated clusters.

    Whole clusters are resampled with replacement, and the mean is the ratio of resampled sums to
    resampled sizes (Davison and Hinkley 1997).
    """
    if not values:
        return (0.0, 1.0)
    sums, sizes = _clusters(values, clusters)
    if min(values) == max(values) and set(values) <= {0.0, 1.0}:
        # Every resample gives the same mean, so the bootstrap interval collapses to a point.
        # Fall back to a Wilson interval on the number of clusters, which is conservative.
        return wilson(int(values[0]) * len(sums), len(sums))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(sums), size=(n_resamples, len(sums)))
    means = sums[idx].sum(axis=1) / sizes[idx].sum(axis=1)
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def cluster_paired_test(
    a: list[float],
    b: list[float],
    clusters: list[str],
    n_resamples: int = 20000,
    seed: int = 0,
) -> dict:
    """Paired comparison of B against A that respects clustering.

    Differences are summed per cluster. The p-value is a two-sided sign-flip randomisation test on
    the cluster sums (under the null each cluster's difference is symmetric about zero), with the
    usual +1 correction so it is never zero. The interval is a cluster bootstrap of the mean
    per-item difference.
    """
    d = [y - x for x, y in zip(a, b, strict=True)]
    sums, sizes = _clusters(d, clusters)
    observed = sums.sum() / sizes.sum()
    rng = np.random.default_rng(seed)
    signs = rng.choice([-1.0, 1.0], size=(n_resamples, len(sums)))
    null = (signs * sums).sum(axis=1) / sizes.sum()
    p = (1 + int(np.sum(np.abs(null) >= abs(observed) - 1e-12))) / (n_resamples + 1)
    lo, hi = cluster_bootstrap_ci(d, clusters, seed=seed)
    return {
        "diff_b_minus_a": float(observed),
        "diff_ci": [lo, hi],
        "p_value": float(p),
        "p_floor": 1.0 / (n_resamples + 1),  # smallest p this test can report
        "clusters": int(len(sums)),
        "discordant_clusters": int(np.sum(sums != 0)),
    }
