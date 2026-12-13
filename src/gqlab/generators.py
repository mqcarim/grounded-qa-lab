"""Answer generators.

`ExtractiveReader` is a deterministic, rule-based reader. It parses the question, reads only the
passages the pipeline retrieves for it, may issue one follow-up retrieval (for two-hop questions),
and abstains when the context does not contain what it needs. It stands in for a language model so
that the benchmark reproduces offline; its numbers measure the pipeline, not language understanding.

`WeakReader` wraps it with seeded, simulated failure: it sometimes states a plausible value that is
not in the context (a hallucination) and sometimes abstains when it should answer.

`FlakyGenerator` simulates timeouts, to check that the pipeline fails safely.

Any object with the same `answer` signature can be plugged in, for example an adapter to a hosted
or local model.
"""

from __future__ import annotations

import difflib
import hashlib
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from .corpus import Passage

Retrieve = Callable[[str], list[Passage]]

CID = re.compile(r"\bC\d{4}\b")
PROJECT = re.compile(r"the ((?:[A-Z][\w'-]*)(?: [A-Z][\w'-]*)*) project")
SITE = re.compile(r"the ((?:[A-Z][\w'-]*)(?: [A-Z][\w'-]*)*) site")
ALIAS = [
    re.compile(r"In which country is (.+?) registered\?"),
    re.compile(r"country of registration of (.+?)\?"),
    re.compile(r"Where is (.+?) registered\?"),
]


@dataclass
class Answer:
    value: str | float | None
    citations: list[str] = field(default_factory=list)
    abstained: bool = False
    reason: str | None = None
    text: str | None = None  # the reply as a user would read it (model readers only)

    @staticmethod
    def abstain(reason: str) -> Answer:
        return Answer(None, [], True, reason)


class Generator(Protocol):
    name: str

    def answer(self, question: str, retrieve: Retrieve) -> Answer: ...


def detect_intent(q: str) -> str | None:
    s = q.lower()
    has_cid = bool(CID.search(q))
    if "integrity" in s or "referral" in s:
        return "integrity_ref"
    if "disburs" in s:
        return "total_disbursed"
    if "registered" in s or "registration" in s:
        return "contractor_country_via_contract" if has_cid else "contractor_country_alias"
    if " site" in s:
        return "site_contractor"
    if "rating" in s or "rated" in s:
        return "safeguard_rating"
    if "region" in s:
        return "project_region"
    if has_cid and any(w in s for w in ("value", "worth", "how large")):
        return "contract_value"
    if has_cid and any(w in s for w in ("firm", "contractor", "company", "who", "signed with")):
        return "contract_contractor"
    return None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def name_similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _norm(a), _norm(b)).ratio()


class ExtractiveReader:
    name = "extractive"
    match_threshold = 0.8

    def answer(self, question: str, retrieve: Retrieve) -> Answer:
        intent = detect_intent(question)
        if intent is None:
            return Answer.abstain("unparsed_question")
        handler = getattr(self, f"_{intent}")
        return handler(question, retrieve)

    # Single-hop lookups -------------------------------------------------------------------
    def _find(self, passages: list[Passage], must: str, pattern: str) -> tuple[str, str] | None:
        rx = re.compile(pattern)
        for p in passages:
            if must in p.text:
                m = rx.search(p.text)
                if m:
                    return m.group(1), p.passage_id
        return None

    def _contract_field(
        self, question: str, retrieve: Retrieve, pattern: str, query: str | None = None
    ) -> Answer:
        m = CID.search(question)
        if not m:
            return Answer.abstain("no_subject")
        cid = m.group(0)
        found = self._find(retrieve(query or question), f"Contract {cid} ", pattern)
        if not found:
            return Answer.abstain("not_in_context")
        return Answer(found[0], [found[1]])

    def _contract_contractor(self, question: str, retrieve: Retrieve) -> Answer:
        return self._contract_field(question, retrieve, r"signed with (.+?) in \d{4}\.")

    def _contract_value(self, question: str, retrieve: Retrieve) -> Answer:
        a = self._contract_field(question, retrieve, r"contract value is ([\d.]+) million")
        if not a.abstained:
            a.value = float(a.value)
        return a

    def _project_field(self, question: str, retrieve: Retrieve, pattern: str) -> Answer:
        m = PROJECT.search(question)
        if not m:
            return Answer.abstain("no_subject")
        found = self._find(retrieve(question), m.group(1), pattern)
        if not found:
            return Answer.abstain("not_in_context")
        return Answer(found[0], [found[1]])

    def _project_region(self, question: str, retrieve: Retrieve) -> Answer:
        return self._project_field(question, retrieve, r"located in the (\w+) region")

    def _safeguard_rating(self, question: str, retrieve: Retrieve) -> Answer:
        return self._project_field(question, retrieve, r"performance as ([a-z ]+?)\.")

    def _integrity_ref(self, question: str, retrieve: Retrieve) -> Answer:
        return self._project_field(question, retrieve, r"reference (IR-\d+-[A-Z]+)")

    # Aggregation ----------------------------------------------------------------------------
    def _total_disbursed(self, question: str, retrieve: Retrieve) -> Answer:
        m = CID.search(question)
        if not m:
            return Answer.abstain("no_subject")
        cid = m.group(0)
        rx = re.compile(rf"disbursement of ([\d.]+) million was made under contract {cid}\.")
        amounts, cites = [], []
        for p in retrieve(question):
            hit = rx.search(p.text)
            if hit:
                amounts.append(float(hit.group(1)))
                cites.append(p.passage_id)
        if not amounts:
            return Answer.abstain("not_in_context")
        return Answer(round(sum(amounts), 2), cites)

    # Two-hop and alias ------------------------------------------------------------------------
    def _country_of(self, name: str, retrieve: Retrieve) -> Answer:
        rx = re.compile(
            r"^(.+?) is a firm registered in (\w+)\.(?: It is commonly referred "
            r"to as (\w+)\.)?"
        )
        best: tuple[float, str, str] | None = None
        for p in retrieve(f"{name} firm registered"):
            m = rx.search(p.text)
            if not m:
                continue
            forms = [m.group(1)] + ([m.group(3)] if m.group(3) else [])
            score = max(name_similarity(name, f) for f in forms)
            if best is None or score > best[0]:
                best = (score, m.group(2), p.passage_id)
        if best is None or best[0] < self.match_threshold:
            return Answer.abstain("entity_not_resolved")
        return Answer(best[1], [best[2]])

    def _contractor_country_via_contract(self, question: str, retrieve: Retrieve) -> Answer:
        # Decompose: first ask for the contract's counterparty, then for that firm's country.
        # Sending the whole question first lets "firm" and "registered" pull in every profile.
        m = CID.search(question)
        sub = f"Contract {m.group(0)} signed with" if m else None
        first = self._contract_field(question, retrieve, r"signed with (.+?) in \d{4}\.", sub)
        if first.abstained:
            return first
        second = self._country_of(str(first.value), retrieve)
        if second.abstained:
            return second
        return Answer(second.value, first.citations + second.citations)

    def _contractor_country_alias(self, question: str, retrieve: Retrieve) -> Answer:
        for rx in ALIAS:
            m = rx.search(question)
            if m:
                return self._country_of(m.group(1), retrieve)
        return Answer.abstain("no_subject")

    def _site_contractor(self, question: str, retrieve: Retrieve) -> Answer:
        m = SITE.search(question)
        if not m:
            return Answer.abstain("no_subject")
        found = self._find(retrieve(question), f"Site {m.group(1)} ", r"under contract (C\d{4})")
        if not found:
            return Answer.abstain("not_in_context")
        cid, first_cite = found
        hop = self._find(
            retrieve(f"Contract {cid} signed with"),
            f"Contract {cid} ",
            r"signed with (.+?) in \d{4}\.",
        )
        if not hop:
            return Answer.abstain("not_in_context")
        return Answer(hop[0], [first_cite, hop[1]])


def _rng(seed: int, question: str) -> random.Random:
    digest = hashlib.sha256(f"{seed}|{question}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "little"))


class WeakReader:
    """Seeded simulation of an unreliable model on top of the extractive reader."""

    def __init__(self, hallucinate: float = 0.12, omit: float = 0.08, seed: int = 0):
        self.inner = ExtractiveReader()
        self.hallucinate = hallucinate
        self.omit = omit
        self.seed = seed
        self.name = f"weak(h={hallucinate},o={omit},seed={seed})"

    def answer(self, question: str, retrieve: Retrieve) -> Answer:
        seen: list[Passage] = []

        def logged(q: str) -> list[Passage]:
            got = retrieve(q)
            seen.extend(got)
            return got

        a = self.inner.answer(question, logged)
        rng = _rng(self.seed, question)
        roll = rng.random()
        if roll < self.hallucinate:
            return Answer(self._invent(a, seen, rng), [seen[0].passage_id] if seen else [])
        if roll < self.hallucinate + self.omit and not a.abstained:
            return Answer.abstain("simulated_omission")
        return a

    @staticmethod
    def _invent(a: Answer, seen: list[Passage], rng: random.Random) -> str | float:
        if isinstance(a.value, float):
            return round(a.value * rng.uniform(1.15, 1.6), 2)
        words = sorted({w for p in seen for w in re.findall(r"\b[A-Z][a-z]{3,}\b", p.text)})
        pick = rng.choice(words) if words else "Unknown"
        return f"{pick} {rng.randint(10, 99)}"  # fabricated: never appears verbatim in context


class AlwaysAbstain:
    """Baseline that never answers. Anything it scores comes from refusals alone."""

    name = "always_abstain"

    def answer(self, question: str, retrieve: Retrieve) -> Answer:
        return Answer.abstain("baseline")


class FlakyGenerator:
    """Times out on a seeded share of calls, after retrieval and reading but before answering.

    Failing late means retrieval work has been spent and partial evidence exists; the pipeline
    must still show no answer and no citations.
    """

    def __init__(self, inner: Generator, timeout_rate: float, seed: int = 0):
        self.inner = inner
        self.timeout_rate = timeout_rate
        self.seed = seed
        self.calls = 0
        self.name = f"flaky({inner.name},t={timeout_rate})"

    def answer(self, question: str, retrieve: Retrieve) -> Answer:
        self.calls += 1
        result = self.inner.answer(question, retrieve)
        if _rng(self.seed + self.calls, question).random() < self.timeout_rate:
            raise TimeoutError("simulated generator timeout")
        return result
