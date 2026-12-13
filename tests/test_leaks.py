"""Leak metrics must be able to see leaks: the deliberately leaky controls must show them."""

from __future__ import annotations

import pytest

from gqlab.generators import ExtractiveReader
from gqlab.pipelines import Arm


@pytest.fixture(scope="module")
def runs(lab):
    out = {}
    for arm in [
        Arm("hybrid", "hybrid"),
        Arm("bm25", "bm25"),
        Arm("vector", "vector"),
        Arm("post", "hybrid", "post"),
        Arm("none", "hybrid", "none"),
        Arm("cite", "hybrid", "cite"),
    ]:
        out[arm.name] = lab.evaluate(arm, ExtractiveReader())
    return out


@pytest.mark.parametrize("arm", ["hybrid", "bm25", "vector", "post"])
def test_filtered_arms_do_not_leak(runs, arm):
    _, _, m = runs[arm]
    assert m["context_leak"]["k"] == 0
    assert m["citation_leak"]["k"] == 0
    assert m["answer_leak"]["k"] == 0


def test_unfiltered_control_leaks(runs):
    _, _, m = runs["none"]
    assert m["context_leak"]["k"] > 0, "leak metric is blind: unfiltered arm shows no leak"
    assert m["answer_leak"]["k"] > 0


def test_citation_filter_hides_leaks_from_citation_check_only(runs):
    _, _, m = runs["cite"]
    assert m["citation_leak"]["k"] == 0
    assert m["context_leak"]["k"] > 0
    assert m["answer_leak"]["k"] > 0


def test_restricted_canary_is_detected(lab, runs):
    records, outcomes, _ = runs["none"]
    leaked = [
        r
        for q, r, o in zip(lab.questions, records, outcomes, strict=True)
        if q.type == "restricted" and q.abstain_reason == "not_permitted" and o.answer_leak
    ]
    assert leaked, "no restricted canary leak was detected in the unfiltered arm"
    assert all(str(r.value).startswith("IR-") for r in leaked)


def test_post_filter_starves_where_pre_filter_does_not(lab):
    store = lab.store
    k = 8
    starved = 0
    for q in lab.questions:
        if q.principal != "public_user":
            continue
        pre = store.search(q.text, q.principal, k, "bm25")
        post = [
            h
            for h in store.search(q.text, None, k, "bm25")
            if h.passage_id in store.permitted_passages(q.principal)
        ]
        if len(pre) == k and len(post) < k:
            starved += 1
    assert starved > 0


def test_disclosure_of_internal_values_is_detected(lab, runs):
    """Not every refused value is a canary: internal figures disclosed to outsiders must count."""
    records, outcomes, _ = runs["none"]
    leaked = [
        q
        for q, o in zip(lab.questions, outcomes, strict=True)
        if q.type != "restricted" and q.abstain_reason == "not_permitted" and o.answer_leak
    ]
    assert leaked, "disclosure of non-restricted refused values is not being detected"
