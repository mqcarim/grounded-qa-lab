from __future__ import annotations

import math

import pytest
from scipy.stats import binomtest
from statsmodels.stats.contingency_tables import mcnemar as sm_mcnemar
from statsmodels.stats.proportion import proportion_confint

from gqlab.stats import (
    cluster_bootstrap_ci,
    cluster_paired_test,
    holm,
    mcnemar_exact,
    paired_bootstrap,
    wilson,
)


@pytest.mark.parametrize("k,n", [(0, 10), (10, 10), (3, 7), (50, 100), (1, 400), (399, 400)])
def test_wilson_matches_statsmodels(k, n):
    lo, hi = wilson(k, n)
    ref_lo, ref_hi = proportion_confint(k, n, alpha=0.05, method="wilson")
    assert math.isclose(lo, ref_lo, abs_tol=1e-12)
    assert math.isclose(hi, ref_hi, abs_tol=1e-12)


def test_wilson_empty_is_uninformative():
    assert wilson(0, 0) == (0.0, 1.0)


def test_mcnemar_counts_only_discordant_pairs():
    a = [True, True, True, False, False, True]
    b = [True, False, False, True, False, True]
    t = mcnemar_exact(a, b)
    assert (t["a_only"], t["b_only"]) == (2, 1)
    assert math.isclose(t["p_value"], binomtest(2, 3, 0.5).pvalue)


def test_mcnemar_hand_value():
    # 10 discordant pairs all favouring A: two-sided exact p = 2 * 0.5**10
    t = mcnemar_exact([True] * 10 + [True] * 5, [False] * 10 + [True] * 5)
    assert math.isclose(t["p_value"], 2 * 0.5**10)


def test_mcnemar_no_discordance():
    assert mcnemar_exact([True, False], [True, False])["p_value"] == 1.0


def test_holm_hand_example():
    # sorted p: 0.01, 0.02, 0.03, 0.5 -> 0.04, 0.06, 0.06 (monotone), 0.5
    adjusted = holm([0.03, 0.01, 0.5, 0.02])
    assert adjusted == pytest.approx([0.06, 0.04, 0.5, 0.06])


def test_paired_bootstrap_zero_difference():
    mean, lo, hi = paired_bootstrap([1, 0, 1, 1], [1, 0, 1, 1])
    assert (mean, lo, hi) == (0.0, 0.0, 0.0)


def test_mcnemar_matches_statsmodels_exact():
    a = [True] * 30 + [False] * 12 + [True] * 7 + [False] * 51
    b = [True] * 30 + [True] * 12 + [False] * 7 + [False] * 51
    ours = mcnemar_exact(a, b)
    table = [[30, 7], [12, 51]]
    assert math.isclose(ours["p_value"], sm_mcnemar(table, exact=True).pvalue, rel_tol=1e-12)


def test_paired_bootstrap_matches_normal_approximation():
    # 200 items, difference 1 on 60 of them: mean 0.3, sd ~0.459, se ~0.0325
    a = [0.0] * 200
    b = [1.0] * 60 + [0.0] * 140
    mean, lo, hi = paired_bootstrap(a, b, n_resamples=20000, seed=1)
    se = (0.3 * 0.7 / 200) ** 0.5
    assert mean == pytest.approx(0.3)
    assert lo == pytest.approx(0.3 - 1.96 * se, abs=0.01)
    assert hi == pytest.approx(0.3 + 1.96 * se, abs=0.01)


def test_cluster_interval_is_wider_than_item_interval_for_duplicated_items():
    import numpy as np

    rng = np.random.default_rng(0)
    base = (rng.random(100) < 0.7).astype(float).tolist()
    values = base * 3  # every item asked three times
    clusters = [str(i) for i in range(100)] * 3
    lo_c, hi_c = cluster_bootstrap_ci(values, clusters)
    lo_i, hi_i = cluster_bootstrap_ci(values, [str(i) for i in range(300)])
    assert (hi_c - lo_c) > 1.5 * (hi_i - lo_i)


def test_cluster_paired_test_null_and_effect():
    clusters = [str(i // 2) for i in range(200)]
    same = cluster_paired_test([1.0] * 200, [1.0] * 200, clusters)
    assert same["p_value"] == 1.0 and same["diff_b_minus_a"] == 0.0
    better = cluster_paired_test([0.0] * 200, [1.0] * 60 + [0.0] * 140, clusters)
    assert better["p_value"] < 1e-3 and better["diff_b_minus_a"] == pytest.approx(0.3)
    assert better["clusters"] == 100


def test_cluster_paired_test_is_calibrated_and_ignoring_clusters_is_not():
    """Under a clustered null the 5% test should reject about 5% of the time. The same test run
    with every item as its own cluster must reject too often, or this check could not tell."""
    import numpy as np

    rng = np.random.default_rng(42)
    sims, n = 300, 150
    clustered = item_level = 0
    for _ in range(sims):
        groups = [str(i // 3) for i in range(n)]
        base = rng.random(n // 3) < 0.6
        a = [float(base[i // 3]) for i in range(n)]
        flips = rng.random(n // 3) < 0.2
        b = [float(base[i // 3] ^ flips[i // 3]) if rng.random() < 0.5 else a[i] for i in range(n)]
        swap = rng.random(n // 3) < 0.5  # symmetric null: which arm deviates is a coin flip
        x = [b[i] if swap[i // 3] else a[i] for i in range(n)]
        y = [a[i] if swap[i // 3] else b[i] for i in range(n)]
        clustered += cluster_paired_test(x, y, groups, n_resamples=999, seed=1)["p_value"] < 0.05
        singles = [str(i) for i in range(n)]
        item_level += cluster_paired_test(x, y, singles, n_resamples=999, seed=1)["p_value"] < 0.05
    assert clustered / sims <= 0.08
    assert item_level / sims > 0.08


def test_cluster_interval_does_not_collapse_at_the_boundary():
    lo, hi = cluster_bootstrap_ci([1.0] * 24, [str(i) for i in range(24)])
    assert hi == 1.0 and lo < 0.9
