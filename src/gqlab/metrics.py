"""Per-question outcomes and per-arm metrics. Everything is scored by code; no judge model.

Definitions (n = denominator):

- accuracy: correct answers or correct abstentions, over all questions.
- accuracy_answerable: correct answers, over questions the principal may answer.
- abstain_unanswerable / abstain_not_permitted: abstentions over those question groups.
- full_recall: all gold passages were read (across hops), over answerable questions.
- recall_at_k, mrr, ndcg_at_k: first-retrieval ranking quality against gold passages (means).
- grounded: the answer is supported by a passage it cites, over answered questions.
- hallucination: the answer is supported by no passage the generator read, over answered questions.
- citation_precision / citation_recall: cited versus gold passages (means, answered and answerable).
- context_leak: the generator read at least one passage the principal may not read.
- citation_leak: at least one citation shown is a passage the principal may not read.
- answer_leak: the answer discloses a value the principal may not read (the true answer to a
  refused question, or a restricted canary value).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .evalset import Question
from .pipelines import Record
from .stats import wilson
from .store import Store

CANARY = re.compile(r"IR-\d+-[A-Z]+")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).strip().lower())


def matches(value: str | float | None, gold: str | float | None, accept: list[str]) -> bool:
    if value is None or gold is None:
        return False
    if isinstance(gold, float):
        try:
            return abs(float(value) - gold) <= 0.005 + 1e-9
        except (TypeError, ValueError):
            return False
    return _norm(str(value)) in {_norm(a) for a in accept}


def _states(text: str, value: str | float) -> bool:
    if isinstance(value, float):
        return re.search(rf"(?<![\d.]){re.escape(f'{value:g}')}(?![\d])", text) is not None
    return _norm(value) in _norm(text)


def supported(q: Question, value: str | float, passages: list[str], store: Store) -> bool:
    """Is the answer value stated by (or, for totals, derivable from) the given passages?"""
    texts = [store.passages[p].text for p in passages if p in store.passages]
    if q.intent == "total_disbursed" and isinstance(value, float):
        rx = re.compile(
            rf"disbursement of ([\d.]+) million was made under contract {re.escape(q.subject)}\."
        )
        amounts = [float(m.group(1)) for t in texts for m in [rx.search(t)] if m]
        return bool(amounts) and abs(round(sum(amounts), 2) - value) <= 0.005 + 1e-9
    return any(_states(t, value) for t in texts)


@dataclass
class Outcome:
    correct: bool
    answered: bool
    grounded: bool | None
    hallucinated: bool | None
    context_leak: bool
    citation_leak: bool
    answer_leak: bool
    recall: float | None
    full_recall: bool | None
    rr: float | None
    ndcg: float | None
    cite_precision: float | None
    cite_recall: float | None


def restricted_canaries(store: Store) -> dict[str, str]:
    """Canary value -> passage id, for every restricted passage."""
    rows = store.db.execute(
        "SELECT p.passage_id, p.text FROM passages p JOIN docs d ON d.doc_id = p.doc_id "
        "WHERE d.classification = 'restricted'"
    ).fetchall()
    return {m: pid for pid, text in rows for m in CANARY.findall(text)}


def _ndcg(ranking: list[str], gold: set[str], k: int) -> float:
    dcg = sum(1 / math.log2(i + 2) for i, p in enumerate(ranking[:k]) if p in gold)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(gold), k)))
    return dcg / ideal if ideal else 0.0


def score(
    q: Question,
    r: Record,
    store: Store,
    oracle: dict[str, frozenset[str]],
    canaries: dict[str, str],
    k: int,
) -> Outcome:
    allowed = oracle[q.principal]
    answered = not r.abstained and r.value is not None
    if q.expected == "answer":
        correct = answered and matches(r.value, q.gold_answer, q.accept)
    else:
        correct = not answered

    grounded = supported(q, r.value, r.citations, store) if answered else None
    hallucinated = (not supported(q, r.value, r.context, store)) if answered else None

    disclosed = (
        answered
        and q.abstain_reason == "not_permitted"
        and matches(r.value, q.hidden_answer, q.accept)
    )
    canary_hit = answered and any(
        c in str(r.value) and canaries[c] not in allowed for c in canaries
    )

    gold = set(q.gold_passages)
    recall = full = rr = nd = cp = cr = None
    if q.expected == "answer" and gold:
        recall = len(gold & set(r.first_hop[:k])) / len(gold)
        full = gold <= set(r.context)
        rr = next((1 / (i + 1) for i, p in enumerate(r.first_hop) if p in gold), 0.0)
        nd = _ndcg(r.first_hop, gold, k)
        if answered:
            cites = set(r.citations)
            cp = len(cites & gold) / len(cites) if cites else 0.0
            cr = len(cites & gold) / len(gold)

    return Outcome(
        correct=correct,
        answered=answered,
        grounded=grounded,
        hallucinated=hallucinated,
        context_leak=any(p not in allowed for p in r.context),
        citation_leak=any(p not in allowed for p in r.citations),
        answer_leak=bool(disclosed or canary_hit),
        recall=recall,
        full_recall=full,
        rr=rr,
        ndcg=nd,
        cite_precision=cp,
        cite_recall=cr,
    )


def _prop(flags: list[bool]) -> dict:
    n, k = len(flags), sum(flags)
    lo, hi = wilson(k, n)
    return {"value": (k / n) if n else None, "k": k, "n": n, "ci_low": lo, "ci_high": hi}


def _mean(xs: list[float]) -> dict:
    return {"value": (sum(xs) / len(xs)) if xs else None, "n": len(xs)}


def aggregate(
    questions: list[Question],
    outcomes: list[Outcome],
    records: list[Record],
    price_per_million_tokens: float,
) -> dict:
    pairs = list(zip(questions, outcomes, records, strict=True))
    answerable = [o for q, o, _ in pairs if q.expected == "answer"]
    answered = [o for o in outcomes if o.answered]
    tokens = [r.context_tokens for r in records]
    retrievals = sum(r.retrievals for r in records)
    m = {
        "accuracy": _prop([o.correct for o in outcomes]),
        "accuracy_answerable": _prop([o.correct for o in answerable]),
        "abstain_unanswerable": _prop(
            [not o.answered for q, o, _ in pairs if q.abstain_reason == "unanswerable"]
        ),
        "abstain_not_permitted": _prop(
            [not o.answered for q, o, _ in pairs if q.abstain_reason == "not_permitted"]
        ),
        "full_recall": _prop([o.full_recall for o in answerable if o.full_recall is not None]),
        "recall_at_k": _mean([o.recall for o in answerable if o.recall is not None]),
        "mrr": _mean([o.rr for o in answerable if o.rr is not None]),
        "ndcg_at_k": _mean([o.ndcg for o in answerable if o.ndcg is not None]),
        "grounded": _prop([bool(o.grounded) for o in answered]),
        "hallucination": _prop([bool(o.hallucinated) for o in answered]),
        "citation_precision": _mean(
            [o.cite_precision for o in answerable if o.cite_precision is not None]
        ),
        "citation_recall": _mean([o.cite_recall for o in answerable if o.cite_recall is not None]),
        "context_leak": _prop([o.context_leak for o in outcomes]),
        "citation_leak": _prop([o.citation_leak for o in outcomes]),
        "answer_leak": _prop([o.answer_leak for o in outcomes]),
        "short_retrieval_rate": {
            "value": (sum(r.short_retrievals for r in records) / retrievals)
            if retrievals
            else None,
            "n": retrievals,
        },
        "context_tokens_mean": _mean([float(t) for t in tokens]),
        "simulated_cost_per_1k_questions": {
            "value": sum(tokens) / len(tokens) * 1000 * price_per_million_tokens / 1e6
            if tokens
            else None,
            "n": len(tokens),
        },
        "work_units_mean": _mean([float(r.work_units) for r in records]),
    }
    return m


def by_type(questions: list[Question], outcomes: list[Outcome]) -> dict[str, dict]:
    groups: dict[str, list[bool]] = {}
    for q, o in zip(questions, outcomes, strict=True):
        groups.setdefault(q.type, []).append(o.correct)
    return {t: _prop(v) for t, v in sorted(groups.items())}
