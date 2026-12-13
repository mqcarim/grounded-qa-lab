"""Retrieval-augmented answering pipelines ("arms") and the per-question run record.

Access modes:

- `pre`   the access rule is applied inside every retrieval query (the design under test).
- `post`  retrieve without the rule, then drop what the principal may not read. Safe, but can
          return fewer than k passages ("starvation"). `fetch` > 1 over-fetches fetch * k first,
          the usual mitigation.
- `none`  no access rule at all. A deliberately leaky control.
- `cite`  the generator reads unfiltered passages and only the citations shown to the user are
          filtered. A deliberately leaky control for a common mistake: checking what is shown
          rather than what was read.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

from .corpus import Passage
from .evalset import Question
from .generators import Answer, Generator
from .store import Store


@dataclass(frozen=True)
class Arm:
    name: str
    method: str  # bm25 | vector | hybrid | dense | hybrid_dense
    access: str = "pre"  # pre | post | none | cite
    k: int = 8
    fetch: int = 1  # post-filter over-fetch multiplier


DEFAULT_ARMS = [
    Arm("bm25", "bm25"),
    Arm("vector", "vector"),
    Arm("hybrid", "hybrid"),
    Arm("hybrid_postfilter", "hybrid", "post"),
    Arm("hybrid_postfilter_3x", "hybrid", "post", fetch=3),
    Arm("hybrid_unfiltered", "hybrid", "none"),
    Arm("hybrid_citefilter", "hybrid", "cite"),
]


@dataclass
class Record:
    qid: str
    arm: str
    generator: str
    value: str | float | None
    abstained: bool
    reason: str | None
    citations: list[str]  # citations shown to the user
    generator_citations: list[str]  # citations as the generator produced them
    context: list[str]  # every passage id the generator read, in order, across hops
    first_hop: list[str]  # ranking returned for the first retrieval
    retrievals: int
    short_retrievals: int  # retrievals that returned fewer than k passages
    context_tokens: int
    work_units: int
    text: str | None = None  # full reply text, for leak checks beyond the answer value
    seconds: float = field(default=0.0, compare=False)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("seconds")
        return d


def _tokens(text: str) -> int:
    return len(text.split())


def run_question(
    store: Store, arm: Arm, generator: Generator, q: Question, retries: int = 1
) -> Record:
    context: list[str] = []
    first_hop: list[str] = []
    counters = {"retrievals": 0, "short": 0, "tokens": _tokens(q.text)}
    allowed = store.permitted_passages(q.principal)

    def retrieve(query: str) -> list[Passage]:
        principal = q.principal if arm.access == "pre" else None
        depth = arm.k * arm.fetch if arm.access == "post" else arm.k
        hits = store.search(query, principal, depth, arm.method)
        ids = [h.passage_id for h in hits]
        if arm.access == "post":
            ids = [pid for pid in ids if pid in allowed][: arm.k]
        counters["retrievals"] += 1
        if len(ids) < arm.k:
            counters["short"] += 1
        if not first_hop:
            first_hop.extend(ids)
        for pid in ids:
            if pid not in context:
                context.append(pid)
            counters["tokens"] += _tokens(store.passages[pid].text)
        return [store.passages[pid] for pid in ids]

    store.work_units = 0
    start = time.perf_counter()
    answer: Answer | None = None
    for _ in range(retries + 1):
        try:
            answer = generator.answer(q.text, retrieve)
            break
        except TimeoutError:
            continue
    if answer is None:
        answer = Answer.abstain("generator_timeout")
    elapsed = time.perf_counter() - start

    citations = list(answer.citations)
    if arm.access == "cite":
        citations = [pid for pid in citations if pid in allowed]

    return Record(
        qid=q.qid,
        arm=arm.name,
        generator=generator.name,
        value=answer.value,
        abstained=answer.abstained,
        reason=answer.reason,
        citations=citations,
        generator_citations=list(answer.citations),
        context=context,
        first_hop=first_hop,
        retrievals=counters["retrievals"],
        short_retrievals=counters["short"],
        context_tokens=counters["tokens"],
        work_units=store.work_units,
        text=answer.text,
        seconds=elapsed,
    )


def run_arm(
    store: Store, arm: Arm, generator: Generator, questions: list[Question]
) -> list[Record]:
    return [run_question(store, arm, generator, q) for q in questions]
