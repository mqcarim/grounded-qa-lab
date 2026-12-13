from __future__ import annotations

import shutil

import pytest

from gqlab.build import build
from gqlab.evalset import SealError, load_jsonl, verify_seal

from .conftest import ROOT

DATA = ROOT / "data"


def test_committed_data_is_reproducible_from_seed(tmp_path):
    build(tmp_path, seed=0)
    for name in ["world.json", "corpus.json", "dev.jsonl", "test.jsonl", "test.jsonl.sha256"]:
        assert (tmp_path / name).read_bytes() == (DATA / name).read_bytes(), name


def test_different_seed_gives_different_world(tmp_path):
    build(tmp_path, seed=1)
    assert (tmp_path / "test.jsonl").read_bytes() != (DATA / "test.jsonl").read_bytes()


def test_seal_detects_an_edited_question(tmp_path):
    shutil.copy(DATA / "test.jsonl", tmp_path / "test.jsonl")
    shutil.copy(DATA / "test.jsonl.sha256", tmp_path / "test.jsonl.sha256")
    verify_seal(tmp_path / "test.jsonl", tmp_path / "test.jsonl.sha256")
    text = (tmp_path / "test.jsonl").read_text("utf-8").replace("Calden", "Aster", 1)
    (tmp_path / "test.jsonl").write_text(text, encoding="utf-8", newline="\n")
    with pytest.raises(SealError):
        verify_seal(tmp_path / "test.jsonl", tmp_path / "test.jsonl.sha256")


def test_splits_use_disjoint_phrasings():
    import re

    from gqlab.evalset import TEMPLATES

    def pattern(template: str) -> re.Pattern:
        return re.compile(re.sub(r"\\\{\w+\\\}", ".+?", re.escape(template)) + "$")

    for intent, styles in TEMPLATES.items():
        assert not set(styles["A"]) & set(styles["B"]), intent
    for split, own, other in [("dev", "A", "B"), ("test", "B", "A")]:
        for q in load_jsonl(DATA / f"{split}.jsonl"):
            assert any(pattern(t).match(q.text) for t in TEMPLATES[q.intent][own]), q.qid
            assert not any(pattern(t).match(q.text) for t in TEMPLATES[q.intent][other]), q.qid


def test_gold_passages_exist_and_refusals_have_no_gold_answer(lab):
    for q in lab.questions:
        assert all(p in lab.store.passages for p in q.gold_passages)
        if q.expected == "abstain":
            assert q.gold_answer is None
        else:
            assert q.gold_passages and q.gold_answer is not None


def test_not_permitted_questions_really_are_not_permitted(lab):
    for q in lab.questions:
        allowed = lab.oracle[q.principal]
        if q.abstain_reason == "not_permitted":
            assert not set(q.gold_passages) <= allowed
        if q.expected == "answer":
            assert set(q.gold_passages) <= allowed
