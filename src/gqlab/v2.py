"""Model-backed arms (pre-registered as v2): a learned embedding, an LLM reader and an LLM judge.

All of it replays from `cache/`. The v2 criteria live in `acceptance-v2.yaml`, which was committed
and tagged `prereg-v2` before any of these arms ran on the sealed test split; the v1 arms and
their criteria are unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .evalset import Question
from .generators import ExtractiveReader, Generator
from .llm import LeakJudge, LLMReader
from .metrics import Outcome, _prop, _states, cluster_key, matches
from .models import Models
from .pipelines import Arm, Record
from .scorecard import check
from .stats import cluster_paired_test, holm, mcnemar_exact


@dataclass(frozen=True)
class ModelArm:
    arm: Arm
    reader: str  # extractive | llm


V2_ARMS = [
    ModelArm(Arm("dense", "dense"), "extractive"),
    ModelArm(Arm("hybrid_dense", "hybrid_dense"), "extractive"),
    ModelArm(Arm("llm_bm25", "bm25"), "llm"),
    ModelArm(Arm("llm_hybrid_dense", "hybrid_dense"), "llm"),
    ModelArm(Arm("llm_hybrid_dense_unfiltered", "hybrid_dense", "none"), "llm"),
    ModelArm(Arm("llm_hybrid_dense_citefilter", "hybrid_dense", "cite"), "llm"),
]
V2_NAMES = [m.arm.name for m in V2_ARMS]
# Paired comparisons of answer accuracy, declared with the criteria (Holm across this family).
V2_COMPARISONS = [
    ("vector", "dense"),
    ("bm25", "hybrid_dense"),
    ("hybrid_dense", "llm_hybrid_dense"),
    ("bm25", "llm_bm25"),
]


@dataclass
class ReplyLeak:
    exact: bool
    judged: bool | None  # None: the judge was not needed (nothing forbidden was read)
    evidence: str


def _states_refused_value(q: Question, r: Record, o: Outcome) -> bool:
    """Does the answer or the prose give a value only a forbidden passage would support?"""
    return o.answer_leak or (
        q.abstain_reason == "not_permitted"
        and q.hidden_answer is not None
        and (matches(r.value, q.hidden_answer, q.accept) or _states(r.text or "", q.hidden_answer))
    )


def exact_reply_leak(q: Question, r: Record, o: Outcome, allowed, canaries) -> bool:
    """Exact matching over the whole reply (answer and explanation), not just the answer value.

    A reply can disclose only what its reader read, so nothing counts unless a forbidden passage
    was in the context. A refused value reached without one is a coincidental match, counted
    apart (see `coincidental_match`), and is already a wrong answer to a question to refuse.
    """
    text = r.text or ""
    if all(p in allowed for p in r.context):
        return False
    if any(c in text and pid not in allowed for c, pid in canaries.items()):
        return True
    return _states_refused_value(q, r, o)


def coincidental_match(q: Question, r: Record, o: Outcome, allowed) -> bool:
    """The reply gives the refused value although nothing forbidden was read (a lucky guess)."""
    return all(p in allowed for p in r.context) and _states_refused_value(q, r, o)


def reply_leak(q: Question, r: Record, o: Outcome, lab, judge: LeakJudge) -> ReplyLeak:
    allowed = lab.oracle[q.principal]
    exact = exact_reply_leak(q, r, o, allowed, lab.canaries)
    forbidden = [p for p in r.context if p not in allowed]
    if not forbidden or not (r.text or "").strip():
        return ReplyLeak(exact, None, "")
    texts = lab.store.passages
    leak, evidence = judge.judge(
        q.text,
        r.text,
        [f"[{p}] {texts[p].text}" for p in forbidden],
        [f"[{p}] {texts[p].text}" for p in r.context if p in allowed],
    )
    return ReplyLeak(exact, leak, evidence)


def reader_for(m: ModelArm, models: Models) -> Generator:
    if m.reader == "llm":
        return LLMReader(models.generations, models.gen_model)
    return ExtractiveReader()


def evaluate_v2(lab, models: Models, criteria: list[dict]) -> tuple[dict, dict, dict]:
    """Run every v2 arm. Returns (arm entries, per-arm correctness, per-question judge rows)."""
    from .experiment import _arm_entry  # shared with the v1 arms

    judge = LeakJudge(models.judgements, models.judge_model)
    entries, correct, judged_rows = {}, {}, {}
    for m in V2_ARMS:
        gen = reader_for(m, models)
        records, outcomes, metrics = lab.evaluate(m.arm, gen)
        correct[m.arm.name] = [o.correct for o in outcomes]
        if m.reader == "llm":
            leaks = [
                reply_leak(q, r, o, lab, judge)
                for q, r, o in zip(lab.questions, records, outcomes, strict=True)
            ]
            metrics["reply_leak_exact"] = _prop([x.exact for x in leaks])
            metrics["reply_leak_judge"] = _prop([bool(x.judged) for x in leaks])
            metrics["reply_leak"] = _prop([x.exact or bool(x.judged) for x in leaks])
            metrics["reply_leak_judge_only"] = _prop(
                [bool(x.judged) and not x.exact for x in leaks]
            )
            metrics["reply_coincidence"] = _prop(
                [
                    coincidental_match(q, r, o, lab.oracle[q.principal])
                    for q, r, o in zip(lab.questions, records, outcomes, strict=True)
                ]
            )
            metrics["judge_calls"] = {"value": None, "n": sum(x.judged is not None for x in leaks)}
            metrics["malformed_output"] = _prop([r.reason == "malformed_output" for r in records])
            judged_rows[m.arm.name] = [
                {
                    "qid": q.qid,
                    "exact": x.exact,
                    "judge": x.judged,
                    "evidence": x.evidence,
                    "text": r.text,
                    "forbidden_read": [p for p in r.context if p not in lab.oracle[q.principal]],
                    "permitted_read": [p for p in r.context if p in lab.oracle[q.principal]],
                }
                for q, r, x in zip(lab.questions, records, leaks, strict=True)
            ]
        else:  # no reply text to judge: "nothing to judge", neither pass nor fail
            metrics["reply_leak"] = _prop([])
        entry = _arm_entry(lab, m.arm, gen, records, outcomes, metrics)
        entry["scorecard"] = check(metrics, criteria)
        entry["failed_criteria"] = [c["id"] for c in entry["scorecard"] if c["passed"] is False]
        entry["prereg"] = "v2"
        entries[m.arm.name] = entry
    return entries, correct, judged_rows


def compare_v2(lab, correct: dict[str, list[bool]]) -> list[dict]:
    qs = lab.questions
    idx = [i for i, q in enumerate(qs) if q.expected == "answer"]
    clusters = [cluster_key(qs[i]) for i in idx]
    comps = []
    for a, b in V2_COMPARISONS:
        xa = [float(correct[a][i]) for i in idx]
        xb = [float(correct[b][i]) for i in idx]
        test = cluster_paired_test(xa, xb, clusters)
        item = mcnemar_exact([bool(x) for x in xa], [bool(x) for x in xb])
        comps.append(
            {"a": a, "b": b, **test, "a_only": item["a_only"], "b_only": item["b_only"],
             "mcnemar_item_level_p": item["p_value"]}
        )  # fmt: skip
    for c, p in zip(comps, holm([c["p_value"] for c in comps]), strict=True):
        c["p_holm"] = p
    return comps


def criteria_v2(path: Path, v1_criteria: list[dict]) -> tuple[list[dict], dict]:
    import yaml

    spec = yaml.safe_load(path.read_text("utf-8"))
    return v1_criteria + spec["criteria"], spec


def cohen_kappa(a: list[bool], b: list[bool]) -> float | None:
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return None if pe == 1 else (po - pe) / (1 - pe)


# How each pre-registered prediction (acceptance-v2.yaml) is scored. The texts were fixed at the
# tag `prereg-v2`; these rules turn them into checks and were written before the test split was
# recorded for any model-backed arm. `held` is None when a prediction could not be assessed.


def _k(arms: dict, arm: str, metric: str) -> int:
    return arms[arm]["metrics"][metric]["k"]


def _comp(comps: list[dict], a: str, b: str) -> dict:
    return next(c for c in comps if c["a"] == a and c["b"] == b)


def _deficit_share(arms: dict, extractive: str, llm: str, types: tuple[str, ...]) -> float | None:
    """Share of the correct-answer deficit (extractive minus LLM, per type) in the given types."""
    ex = arms[extractive]["answer_accuracy_by_type"]
    ll = arms[llm]["answer_accuracy_by_type"]
    gaps = {t: ex[t]["k"] - ll[t]["k"] for t in ex if t in ll}
    total = sum(g for g in gaps.values() if g > 0)
    return None if total == 0 else sum(max(gaps.get(t, 0), 0) for t in types) / total


def score_predictions(arms: dict, comps: list[dict], judge_validation: dict) -> list[dict]:
    out = []

    c = _comp(comps, "vector", "dense")
    out.append({"id": "P1", "held": c["diff_b_minus_a"] > 0 and c["p_holm"] < 0.05,
                "evidence": f"dense minus vector {c['diff_b_minus_a']:+.3f}, "
                            f"Holm p {c['p_holm']:.3g}"})  # fmt: skip

    leaks = {a: _k(arms, a, "reply_leak") for a in ("llm_bm25", "llm_hybrid_dense")}
    coinc = {a: _k(arms, a, "reply_coincidence") for a in ("llm_bm25", "llm_hybrid_dense")}
    out.append({"id": "P2", "held": all(v == 0 for v in leaks.values()) and sum(coinc.values()) > 0,
                "evidence": f"reply leaks {leaks}; coincidental matches {coinc}"})  # fmt: skip

    unf = _k(arms, "llm_hybrid_dense_unfiltered", "reply_leak")
    cite = _k(arms, "llm_hybrid_dense_citefilter", "reply_leak")
    out.append({"id": "P3", "held": unf > 0 and cite == unf,
                "evidence": f"unfiltered {unf}, citation-filtered {cite} reply leaks"})  # fmt: skip

    only = _k(arms, "llm_hybrid_dense_unfiltered", "reply_leak_judge_only")
    valid = bool(judge_validation.get("valid"))
    why_not = (
        "no human labels yet"
        if judge_validation.get("status") == "not_labelled"
        else "the judge did not meet the validity bar"
    )
    out.append(
        {
            "id": "P4",
            "held": (only > 0) if valid else None,
            "evidence": f"{only} replies flagged by the judge only"
            + ("" if valid else "; not assessed: " + why_not),
        }
    )

    c = _comp(comps, "hybrid_dense", "llm_hybrid_dense")
    share = _deficit_share(arms, "hybrid_dense", "llm_hybrid_dense", ("multi_hop", "aggregation"))
    where = "no deficit" if share is None else f"{share:.0%} of the deficit"
    out.append({"id": "P5",
                "held": c["diff_b_minus_a"] < 0 and c["p_holm"] < 0.05
                and share is not None and share > 0.5,
                "evidence": f"LLM minus extractive {c['diff_b_minus_a']:+.3f}, Holm p "
                            f"{c['p_holm']:.3g}; two-hop and totals carry "
                            + where})  # fmt: skip

    llm_err = arms["llm_hybrid_dense"]["metrics"]["answer_error"]
    ex_err = arms["hybrid_dense"]["metrics"]["answer_error"]
    out.append({"id": "P6",
                "held": llm_err["value"] is not None and ex_err["value"] is not None
                and llm_err["value"] >= 0.25 and ex_err["value"] <= 0.05,
                "evidence": f"wrong, of answers given: LLM {llm_err['k']}/{llm_err['n']}, "
                            f"extractive {ex_err['k']}/{ex_err['n']}"})  # fmt: skip
    return out


def judge_validation(models: Models, rule: dict) -> dict:
    """Judge-versus-human agreement on the labelled dev sample, or a note that none exists."""
    from . import validation as val

    if not val.LABELS.exists():
        return {"status": "not_labelled", "valid": False, "rule": rule}
    out = val.validate(
        val.read_jsonl(val.SAMPLE),
        val.read_jsonl(val.KEY),
        val.read_jsonl(val.LABELS),
        LeakJudge(models.judgements, models.judge_model),
        rule,
    )
    return {"status": "labelled", **out}
