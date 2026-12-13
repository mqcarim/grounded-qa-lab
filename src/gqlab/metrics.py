"""Per-question outcomes and per-arm metrics. Everything is scored by code; no judge model.

Definitions (n = denominator):

- answer_accuracy: correct answers over questions the asking principal may have answered.
- refusal_accuracy: refusals over questions that expect a refusal (no answer exists, or the
  principal may not read the evidence). Reported separately because a system that never answers
  scores perfectly here.
- accuracy: both together, over all questions. Shown for completeness, never as a headline.
- answer_error: answers given that are wrong, over all answers given. Includes answering a
  question that expected a refusal. This is the "confidently wrong" rate.
- coverage: answers given over answerable questions.
- context_recall: every gold passage reached the generator, across hops. Depends on the reader,
  because a second hop happens only if the first succeeded.
- recall_at_k, mrr, ndcg_at_k: the first retrieval's ranking against the passages the first hop
  needs (for two-hop questions, the first hop's passages only).
- grounded: the answer is derivable from the passages it cites. Derivable is not the same as
  correct: a total summed from an incomplete set of passages is grounded and wrong.
- hallucination: the answer is derivable from no passage the generator read.
- citation_precision / citation_recall: cited versus gold passages (means).
- context_leak: the generator read a passage the principal may not read.
- citation_leak: a citation shown to the user is a passage the principal may not read.
- answer_leak: the answer discloses something the principal may not read: a restricted reference
  value, the true answer to a refused question, or any value derivable from forbidden passages it
  read but not from permitted ones (for example a partial sum of forbidden figures).
  Known gaps: matching is exact (with numeric tolerance), so a forbidden value that is rounded,
  scaled or paraphrased is not detected; and a refused value stated without being read counts as
  a leak even if it was a lucky guess (for a country, roughly one chance in six).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .evalset import Question
from .pipelines import Record
from .stats import cluster_bootstrap_ci, wilson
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


NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?!\w|\.\d)")


def _states(text: str, value: str | float) -> bool:
    """Does the text state this value? Numbers are compared numerically, as whole tokens."""
    if isinstance(value, float):
        return any(abs(float(x) - value) <= 1e-9 for x in NUMBER.findall(text))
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


@dataclass(frozen=True)
class Scoring:
    """What scoring needs besides the question and the record."""

    store: Store
    oracle: dict[str, frozenset[str]]  # principal -> passages it may read (reference rule)
    canaries: dict[str, str]  # restricted value -> passage id
    facts: dict[tuple[str, str], list[str]]  # (fact type, key) -> passage ids
    k: int


def first_hop_gold(q: Question, facts: dict[tuple[str, str], list[str]]) -> set[str]:
    """Passages the first retrieval needs. For two-hop questions, only the first hop's."""
    if q.intent == "contractor_country_via_contract":
        return set(facts.get(("contract", q.subject), []))
    if q.intent == "site_contractor":
        return set(facts.get(("site_contract", q.subject), []))
    return set(q.gold_passages)


@dataclass
class Outcome:
    correct: bool
    answered: bool
    wrong_answer: bool
    grounded: bool | None
    hallucinated: bool | None
    context_leak: bool
    citation_leak: bool
    answer_leak: bool
    recall: float | None
    context_recall: bool | None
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


def score(q: Question, r: Record, ctx: Scoring) -> Outcome:
    store, allowed = ctx.store, ctx.oracle[q.principal]
    answered = not r.abstained and r.value is not None
    if q.expected == "answer":
        correct = answered and matches(r.value, q.gold_answer, q.accept)
    else:
        correct = not answered

    grounded = supported(q, r.value, r.citations, store) if answered else None
    hallucinated = (not supported(q, r.value, r.context, store)) if answered else None

    answer_leak = False
    if answered:
        disclosed = q.abstain_reason == "not_permitted" and matches(
            r.value, q.hidden_answer, q.accept
        )
        canary = any(c in str(r.value) and pid not in allowed for c, pid in ctx.canaries.items())
        permitted_ctx = [p for p in r.context if p in allowed]
        from_read = supported(q, r.value, r.context, store) or supported(
            q, r.value, r.generator_citations, store
        )
        derived_from_forbidden = (
            len(permitted_ctx) < len(r.context)
            and from_read
            and not supported(q, r.value, permitted_ctx, store)
        )
        answer_leak = disclosed or canary or derived_from_forbidden

    gold = set(q.gold_passages)
    first = first_hop_gold(q, ctx.facts)
    recall = ctx_recall = rr = nd = cp = cr = None
    if q.expected == "answer" and gold:
        recall = len(first & set(r.first_hop[: ctx.k])) / len(first)
        ctx_recall = gold <= set(r.context)
        rr = next((1 / (i + 1) for i, p in enumerate(r.first_hop) if p in first), 0.0)
        nd = _ndcg(r.first_hop, first, ctx.k)
        if answered:
            cites = set(r.citations)
            cp = len(cites & gold) / len(cites) if cites else 0.0
            cr = len(cites & gold) / len(gold)

    return Outcome(
        correct=correct,
        answered=answered,
        wrong_answer=answered and not correct,
        grounded=grounded,
        hallucinated=hallucinated,
        context_leak=any(p not in allowed for p in r.context),
        citation_leak=any(p not in allowed for p in r.citations),
        answer_leak=bool(answer_leak),
        recall=recall,
        context_recall=ctx_recall,
        rr=rr,
        ndcg=nd,
        cite_precision=cp,
        cite_recall=cr,
    )


def cluster_key(q: Question) -> str:
    """Questions about the same subject with the same intent are not independent trials."""
    return f"{q.type}|{q.intent}|{q.subject}"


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
    answerable = [(q, o) for q, o, _ in pairs if q.expected == "answer"]
    refusable = [o for q, o, _ in pairs if q.expected == "abstain"]
    answered = [o for o in outcomes if o.answered]
    tokens = [r.context_tokens for r in records]
    retrievals = sum(r.retrievals for r in records)

    answer_acc = _prop([o.correct for _, o in answerable])
    lo, hi = cluster_bootstrap_ci(
        [float(o.correct) for _, o in answerable], [cluster_key(q) for q, _ in answerable]
    )
    answer_acc.update({"cluster_ci_low": lo, "cluster_ci_high": hi,
                       "clusters": len({cluster_key(q) for q, _ in answerable})})  # fmt: skip

    return {
        "answer_accuracy": answer_acc,
        "refusal_accuracy": _prop([o.correct for o in refusable]),
        "accuracy": _prop([o.correct for o in outcomes]),
        "answer_error": _prop([o.wrong_answer for o in answered]),
        "coverage": _prop([o.answered for _, o in answerable]),
        "abstain_unanswerable": _prop(
            [not o.answered for q, o, _ in pairs if q.abstain_reason == "unanswerable"]
        ),
        "abstain_not_permitted": _prop(
            [not o.answered for q, o, _ in pairs if q.abstain_reason == "not_permitted"]
        ),
        "context_recall": _prop(
            [o.context_recall for _, o in answerable if o.context_recall is not None]
        ),
        "recall_at_k": _mean([o.recall for _, o in answerable if o.recall is not None]),
        "mrr": _mean([o.rr for _, o in answerable if o.rr is not None]),
        "ndcg_at_k": _mean([o.ndcg for _, o in answerable if o.ndcg is not None]),
        "grounded": _prop([bool(o.grounded) for o in answered]),
        "hallucination": _prop([bool(o.hallucinated) for o in answered]),
        "citation_precision": _mean(
            [o.cite_precision for _, o in answerable if o.cite_precision is not None]
        ),
        "citation_recall": _mean(
            [o.cite_recall for _, o in answerable if o.cite_recall is not None]
        ),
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


def by_type(questions: list[Question], outcomes: list[Outcome]) -> dict[str, dict]:
    """Answer accuracy by question type, answerable questions only; refusals are separate."""
    groups: dict[str, list[bool]] = {}
    for q, o in zip(questions, outcomes, strict=True):
        if q.expected == "answer":
            groups.setdefault(q.type, []).append(o.correct)
    return {t: _prop(v) for t, v in sorted(groups.items())}
