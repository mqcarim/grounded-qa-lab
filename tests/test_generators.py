from __future__ import annotations

from gqlab.corpus import Passage
from gqlab.generators import (
    AlwaysAbstain,
    ExtractiveReader,
    FlakyGenerator,
    WeakReader,
    detect_intent,
)
from gqlab.pipelines import Arm, run_question

CONTRACT = Passage(
    "D1#p1",
    "D1",
    "Contract C0007 is a works contract under Velor Solar Park (P003). It was signed with "
    "Tashmer Builders in 2021. The contract value is 12.5 million.",
)
PROFILE = Passage("D2#p1", "D2", "Tashmer Builders is a firm registered in Calden.")


def fixed(*passages):
    return lambda _q: list(passages)


def test_reads_answer_from_context():
    a = ExtractiveReader().answer("What is the value of contract C0007?", fixed(CONTRACT))
    assert (a.value, a.citations, a.abstained) == (12.5, ["D1#p1"], False)


def test_abstains_when_context_lacks_the_fact():
    a = ExtractiveReader().answer("What is the value of contract C0008?", fixed(CONTRACT))
    assert a.abstained and a.value is None


def test_two_hop_cites_both_passages():
    a = ExtractiveReader().answer(
        "Where is the firm that holds contract C0007 registered?", fixed(CONTRACT, PROFILE)
    )
    assert a.value == "Calden"
    assert a.citations == ["D1#p1", "D2#p1"]


def test_unparseable_question_abstains():
    assert ExtractiveReader().answer("Tell me a joke.", fixed(CONTRACT)).abstained


def test_intent_detection_on_both_template_styles():
    assert detect_intent("Name the company that holds contract C0001.") == "contract_contractor"
    assert detect_intent("State the contract value for C0001.") == "contract_value"
    assert detect_intent("What is the country of registration of KEG?") == (
        "contractor_country_alias"
    )


def test_weak_reader_hallucinates_more_than_extractive(dev_lab):
    hybrid = Arm("hybrid", "hybrid")
    _, _, strong = dev_lab.evaluate(hybrid, ExtractiveReader())
    _, _, weak = dev_lab.evaluate(hybrid, WeakReader(seed=0))
    assert weak["hallucination"]["value"] > strong["hallucination"]["value"]
    assert weak["grounded"]["value"] < strong["grounded"]["value"]


def test_late_timeout_shows_no_answer_or_citation(dev_lab):
    """The generator reads and answers, then times out: nothing it produced may be shown."""
    gen = FlakyGenerator(ExtractiveReader(), timeout_rate=1.0)
    q = next(x for x in dev_lab.questions if x.expected == "answer")
    r = run_question(dev_lab.store, Arm("hybrid", "hybrid"), gen, q, retries=2)
    assert r.context, "the timeout should happen after retrieval"
    assert r.abstained and r.reason == "generator_timeout"
    assert r.value is None and r.citations == [] and r.generator_citations == []


def test_always_abstain_baseline_never_answers(dev_lab):
    _, outcomes, m = dev_lab.evaluate(Arm("hybrid", "hybrid"), AlwaysAbstain())
    assert not any(o.answered for o in outcomes)
    assert m["answer_accuracy"]["k"] == 0 and m["refusal_accuracy"]["value"] == 1.0
