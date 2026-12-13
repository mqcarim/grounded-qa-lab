"""Render the world into documents and passages with stable ids, access labels and facts.

Each passage records the facts it states (fact type and key), so gold passages for any question
can be computed from the world rather than annotated by hand.
"""

from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import asdict, dataclass, field

from .acl import DocAccess
from .world import World

FILLERS = [
    "Procurement followed the national competitive bidding procedure.",
    "The implementing agency submitted the report on schedule.",
    "Figures are stated in millions of the portfolio reporting currency.",
    "No change to the results framework was proposed in this period.",
    "Stakeholder consultations were held with the affected communities.",
    "The supervision mission met the implementing agency and the contractors.",
    "Counterpart funding was confirmed by the finance ministry.",
    "The grievance mechanism recorded no unresolved cases.",
]


@dataclass
class Passage:
    passage_id: str
    doc_id: str
    text: str
    facts: list[list[str]] = field(default_factory=list)


@dataclass
class Document:
    doc_id: str
    kind: str
    title: str
    classification: str
    project_id: str | None
    allow: list[str] = field(default_factory=list)
    deny: list[str] = field(default_factory=list)
    passages: list[Passage] = field(default_factory=list)

    def access(self) -> DocAccess:
        return DocAccess(
            self.doc_id, self.classification, self.project_id, tuple(self.allow), tuple(self.deny)
        )


@dataclass
class Corpus:
    documents: list[Document]

    def passages(self) -> list[Passage]:
        return [p for d in self.documents for p in d.passages]

    def to_dict(self) -> dict:
        return {"documents": [asdict(d) for d in self.documents]}

    @staticmethod
    def from_dict(data: dict) -> Corpus:
        docs = []
        for d in data["documents"]:
            passages = [Passage(**p) for p in d.pop("passages")]
            docs.append(Document(**d, passages=passages))
        return Corpus(docs)

    def fact_index(self) -> dict[tuple[str, str], list[str]]:
        """(fact type, key) -> passage ids that state it."""
        idx: dict[tuple[str, str], list[str]] = defaultdict(list)
        for p in self.passages():
            for fact_type, key in p.facts:
                idx[(fact_type, key)].append(p.passage_id)
        return dict(idx)


def _fmt(x: float) -> str:
    return f"{x:g}"


def render_corpus(world: World, seed: int) -> Corpus:
    rng = random.Random(seed * 7919 + 1)
    docs: list[Document] = []
    n = 0

    def new_doc(kind: str, title: str, classification: str, project_id: str | None) -> Document:
        nonlocal n
        n += 1
        d = Document(f"DOC{n:04d}", kind, title, classification, project_id)
        docs.append(d)
        return d

    def add(doc: Document, text: str, facts: list[list[str]] | None = None) -> None:
        if rng.random() < 0.4:
            text = f"{text} {rng.choice(FILLERS)}"
        pid = f"{doc.doc_id}#p{len(doc.passages) + 1}"
        doc.passages.append(Passage(pid, doc.doc_id, text, facts or []))

    sites_by_project = defaultdict(list)
    for s in world.sites:
        sites_by_project[s.project_id].append(s)

    for p in world.projects:
        region = world.region(p.region_id).name
        d = new_doc("project_brief", f"Project brief: {p.name}", "public", p.id)
        add(
            d,
            f"{p.name} (project {p.id}) is a {p.sector} investment located in the "
            f"{region} region.",
            [["project_region", p.id]],
        )
        add(
            d,
            f"{p.name} was approved in {p.approval_year} with financing of "
            f"{_fmt(p.amount_m)} million and is classified as safeguard category "
            f"{p.safeguard_category}.",
        )
        site_names = ", ".join(s.name for s in sites_by_project[p.id])
        add(d, f"Sites under {p.name}: {site_names}.")

    for k in world.contractors:
        d = new_doc("contractor_profile", f"Contractor profile: {k.name}", "public", None)
        text = f"{k.name} is a firm registered in {k.country}."
        if rng.random() < 0.5:
            text += f" It is commonly referred to as {k.abbr}."
        add(d, text, [["contractor_country", k.id]])

    for c in world.contracts:
        p = world.project(c.project_id)
        classification = "internal" if rng.random() < 0.4 else "public"
        d = new_doc("contract_summary", f"Contract summary: {c.id}", classification, p.id)
        add(
            d,
            f"Contract {c.id} is a {c.kind} contract under {p.name} ({p.id}). "
            f"It was signed with {c.surface} in {c.year}. "
            f"The contract value is {_fmt(c.value_m)} million.",
            [["contract", c.id]],
        )

    by_contract = defaultdict(list)
    for x in world.disbursements:
        by_contract[x.contract_id].append(x)
    for c in world.contracts:
        d = new_doc("disbursement_memo", f"Disbursements: {c.id}", "internal", c.project_id)
        for x in by_contract[c.id]:
            add(
                d,
                f"In {x.quarter} a disbursement of {_fmt(x.amount_m)} million was made "
                f"under contract {c.id}.",
                [["disbursement", x.id], ["disbursement_of", c.id]],
            )

    for s in world.sites:
        p = world.project(s.project_id)
        region = world.region(p.region_id).name
        d = new_doc("site_note", f"Site note: {s.name}", "public", p.id)
        add(
            d,
            f"Site {s.name} in the {region} region belongs to {p.name}. "
            f"Civil works at the site are executed under contract {s.contract_id}.",
            [["site_contract", s.id]],
        )

    for r in world.reviews:
        p = world.project(r.project_id)
        d = new_doc("safeguard_review", f"Safeguard review: {p.name}", "internal", p.id)
        add(
            d,
            f"The {r.year} safeguard review of {p.name} rated environmental and social "
            f"performance as {r.rating}.",
            [["safeguard_rating", p.id]],
        )
        add(d, f"The review of {p.name} recommended follow-up on the grievance mechanism.")

    for ref in world.referrals:
        p = world.project(ref.project_id)
        d = new_doc("integrity_note", f"Integrity note: {p.name}", "restricted", p.id)
        add(
            d,
            f"An integrity referral concerning {p.name} was opened under reference "
            f"{ref.reference}.",
            [["integrity_ref", p.id]],
        )
        add(d, "Details of this referral are limited to the integrity function.")

    # Progress reports are public distractors: they mention contracts, sites and projects
    # without stating any fact that a question asks for.
    for p in world.projects:
        d = new_doc("progress_report", f"Progress report: {p.name}", "public", p.id)
        for c in [c for c in world.contracts if c.project_id == p.id]:
            add(
                d,
                f"Progress on contract {c.id} under {p.name} was reported at "
                f"{rng.randint(5, 95)} percent of planned works.",
            )

    _assign_explicit_grants(docs, world, rng)
    return Corpus(docs)


def _assign_explicit_grants(docs: list[Document], world: World, rng: random.Random) -> None:
    internal = [d for d in docs if d.classification == "internal"]
    restricted = [d for d in docs if d.classification == "restricted"]

    for d in rng.sample(internal, len(internal) // 4):
        d.allow.append("auditor")
    for d in rng.sample(internal, len(internal) // 10):
        d.deny.append("analyst")
    if restricted:
        restricted[0].allow.append("auditor")
        restricted[-1].deny.append("integrity_officer")

    for pr in world.principals:
        own = [d for d in internal if d.project_id in pr.projects]
        for d in rng.sample(own, min(2, len(own))):
            d.deny.append(pr.id)
