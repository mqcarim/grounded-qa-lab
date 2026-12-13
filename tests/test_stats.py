from __future__ import annotations

import math

import pytest
from scipy.stats import binomtest
from statsmodels.stats.proportion import proportion_confint

from gqlab.stats import holm, mcnemar_exact, paired_bootstrap, wilson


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


def test_paired_bootstrap_brackets_mean():
    a = [0.0] * 50 + [1.0] * 50
    b = [1.0] * 70 + [0.0] * 30
    mean, lo, hi = paired_bootstrap(a, b, seed=3)
    assert lo < mean < hi
