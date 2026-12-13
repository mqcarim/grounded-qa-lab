from __future__ import annotations

import pytest

from gqlab.embed import embed
from gqlab.metrics import _ndcg
from gqlab.store import fts_query, rrf


def test_rrf_hand_computed():
    fused = dict(rrf([["a", "b", "c"], ["b", "c", "d"]], k=60))
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["d"] == pytest.approx(1 / 63)
    order = [pid for pid, _ in rrf([["a", "b", "c"], ["b", "c", "d"]], k=60)]
    assert order == ["b", "c", "a", "d"]


def test_rrf_ties_break_on_id():
    assert [p for p, _ in rrf([["y"], ["x"]])] == ["x", "y"]


def test_fts_query_quotes_terms_and_drops_stopwords():
    assert fts_query("What is the value of contract C0012?") == '"value" OR "contract" OR "c0012"'


def test_hashing_embedder_is_deterministic_and_normalised():
    a, b = embed("Kessa River Bridge"), embed("Kessa River Bridge")
    assert (a == b).all()
    assert abs(float(a @ a) - 1.0) < 1e-12


def test_character_ngrams_tolerate_a_dropped_letter():
    target = embed("Korvanbel Engineering Group")
    typo = embed("Korvnbel Engineering Group")
    other = embed("Dorquin Engineering Group")
    assert float(target @ typo) > float(target @ other)


def test_ndcg_hand_values():
    assert _ndcg(["g", "x"], {"g"}, 8) == pytest.approx(1.0)
    assert _ndcg(["x", "g"], {"g"}, 8) == pytest.approx(1 / 1.5849625007211562)
    assert _ndcg(["x", "y"], {"g"}, 8) == 0.0
