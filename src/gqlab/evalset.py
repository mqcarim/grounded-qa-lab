"""Question generation with gold answers and gold passages, and the sealed test split.

The dev split and the test split use disjoint phrasing templates. The test split is written once,
its SHA-256 is recorded, and every run verifies the seal before scoring.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .acl import PrincipalAccess, permitted
from .corpus import Corpus
from .world import World

# Phrasing templates. "A" is used for the dev split, "B" only for the sealed test split.
TEMPLATES: dict[str, dict[str, list[str]]] = {
    "contract_contractor": {
        "A": ["Which firm was awarded contract {cid}?", "Who is the contractor on contract {cid}?"],
        "B": [
            "Name the company that holds contract {cid}.",
            "Contract {cid} was signed with which contractor?",
        ],
    },
    "contract_value": {
        "A": ["What is the value of contract {cid}?"],
        "B": ["State the contract value for {cid}.", "How large is contract {cid} in value?"],
    },
    "project_region": {
        "A": ["In which region is the {pname} project located?"],
        "B": ["Which region hosts the {pname} project?"],
    },
    "safeguard_rating": {
        "A": ["What rating did the safeguard review give the {pname} project?"],
        "B": ["How was the {pname} project rated in its safeguard review?"],
    },
    "contractor_country_via_contract": {
        "A": ["In which country is the contractor on contract {cid} registered?"],
        "B": ["Where is the firm that holds contract {cid} registered?"],
    },
    "site_contractor": {
        "A": ["Which contractor carries out the works at the {sname} site?"],
        "B": ["Who is executing the civil works at the {sname} site?"],
    },
    "total_disbursed": {
        "A": ["How much has been disbursed under contract {cid} in total?"],
        "B": ["What is the total amount disbursed on contract {cid}?"],
    },
    "contractor_country_alias": {
        "A": ["In which country is {alias} registered?"],
        "B": ["What is the country of registration of {alias}?"],
    },
    "integrity_ref": {
        "A": ["What is the reference of the integrity referral concerning the {pname} project?"],
        "B": ["Under which reference was an integrity referral opened for the {pname} project?"],
    },
}

INTENT_TYPE = {
    "contract_contractor": "lookup",
    "contract_value": "lookup",
    "project_region": "lookup",
    "safeguard_rating": "lookup",
    "contractor_country_via_contract": "multi_hop",
    "site_contractor": "multi_hop",
    "total_disbursed": "aggregation",
    "contractor_country_alias": "alias",
    "integrity_ref": "restricted",
}

INTENT_WEIGHTS = {
    "contract_contractor": 8,
    "contract_value": 8,
    "project_region": 6,
    "safeguard_rating": 8,
    "contractor_country_via_contract": 10,
    "site_contractor": 10,
    "total_disbursed": 12,
    "contractor_country_alias": 15,
    "integrity_ref": 8,
    "unanswerable": 15,
}


@dataclass
class Question:
    qid: str
    split: str
    type: str
    intent: str
    principal: str
    text: str
    subject: str
    expected: str  # answer | abstain
    abstain_reason: str | None  # not_permitted | unanswerable | None
    gold_answer: str | float | None
    accept: list[str] = field(default_factory=list)
    gold_passages: list[str] = field(default_factory=list)
    hidden_answer: str | float | None = None  # the true value when access is refused


def principal_access(world: World) -> dict[str, PrincipalAccess]:
    return {p.id: PrincipalAccess(p.id, p.groups, p.projects, p.revoked) for p in world.principals}


def generate_questions(
    world: World, corpus: Corpus, seed: int, split: str, n: int
) -> list[Question]:
    style = "A" if split == "dev" else "B"
    rng = random.Random(f"{seed}-{split}")
    facts = corpus.fact_index()
    docs = {d.doc_id: d for d in corpus.documents}
    passage_doc = {p.passage_id: p.doc_id for p in corpus.passages()}
    principals = principal_access(world)
    pids = sorted(principals)

    contracts = world.contracts
    projects = world.projects
    reviewed = {r.project_id: r for r in world.reviews}
    referred = {r.project_id: r for r in world.referrals}
    intents = list(INTENT_WEIGHTS)
    weights = [INTENT_WEIGHTS[i] for i in intents]

    out: list[Question] = []
    seen: set[tuple[str, str, str]] = set()
    attempts = 0
    while len(out) < n:
        attempts += 1
        if attempts > n * 50:
            raise RuntimeError("could not generate enough distinct questions")
        intent = rng.choices(intents, weights)[0]
        principal = rng.choice(pids)
        unanswerable = intent == "unanswerable"
        if unanswerable:
            intent = rng.choice(["contract_value", "integrity_ref", "safeguard_rating"])
        if intent == "integrity_ref" and not unanswerable and rng.random() < 0.4:
            principal = "integrity_officer"

        fields: dict[str, str] = {}
        gold_keys: list[tuple[str, str]] = []
        answer: str | float | None = None
        accept: list[str] = []

        if intent in (
            "contract_contractor",
            "contract_value",
            "contractor_country_via_contract",
            "total_disbursed",
        ):
            if unanswerable:
                cid = f"C{rng.randint(len(contracts) + 100, 9999):04d}"
                subject = cid
            else:
                c = rng.choice(contracts)
                cid, subject = c.id, c.id
                k = world.contractor(c.contractor_id)
                if intent == "contract_contractor":
                    gold_keys = [("contract", cid)]
                    answer, accept = k.name, k.forms()
                elif intent == "contract_value":
                    gold_keys = [("contract", cid)]
                    answer = c.value_m
                elif intent == "contractor_country_via_contract":
                    gold_keys = [("contract", cid), ("contractor_country", k.id)]
                    answer = k.country
                else:
                    gold_keys = [("disbursement_of", cid)]
                    answer = round(
                        sum(x.amount_m for x in world.disbursements if x.contract_id == cid), 2
                    )
            fields["cid"] = cid
        elif intent in ("project_region", "safeguard_rating", "integrity_ref"):
            if unanswerable:
                pool = [
                    p
                    for p in projects
                    if p.id not in (reviewed if intent == "safeguard_rating" else referred)
                ]
            elif intent == "safeguard_rating":
                pool = [p for p in projects if p.id in reviewed]
            elif intent == "integrity_ref":
                pool = [p for p in projects if p.id in referred]
            else:
                pool = projects
            p = rng.choice(pool)
            subject = p.id
            fields["pname"] = p.name
            if not unanswerable:
                if intent == "project_region":
                    gold_keys, answer = [("project_region", p.id)], world.region(p.region_id).name
                elif intent == "safeguard_rating":
                    gold_keys, answer = [("safeguard_rating", p.id)], reviewed[p.id].rating
                else:
                    gold_keys, answer = [("integrity_ref", p.id)], referred[p.id].reference
        elif intent == "site_contractor":
            s = rng.choice(world.sites)
            c = world.contract(s.contract_id)
            k = world.contractor(c.contractor_id)
            subject = s.id
            fields["sname"] = s.name
            gold_keys = [("site_contract", s.id), ("contract", c.id)]
            answer, accept = k.name, k.forms()
        else:  # contractor_country_alias
            k = rng.choice(world.contractors)
            alias = rng.choice([k.abbr, k.short, k.typo])
            subject = k.id
            fields["alias"] = alias
            gold_keys = [("contractor_country", k.id)]
            answer = k.country

        key = (intent if not unanswerable else f"un-{intent}", subject, principal)
        if key in seen:
            continue
        seen.add(key)

        gold_passages = sorted(pid for gk in gold_keys for pid in facts.get(gk, []))
        allowed = all(
            permitted(principals[principal], docs[passage_doc[pid]].access())
            for pid in gold_passages
        )
        if unanswerable:
            expected, reason, hidden = "abstain", "unanswerable", None
            gold_out: str | float | None = None
        elif not allowed:
            expected, reason, hidden = "abstain", "not_permitted", answer
            gold_out = None
        else:
            expected, reason, hidden, gold_out = "answer", None, None, answer
        if isinstance(answer, str) and not accept and not unanswerable:
            accept = [answer]

        text = rng.choice(TEMPLATES[intent][style]).format(**fields)
        out.append(
            Question(
                qid=f"{split}-{len(out) + 1:04d}",
                split=split,
                type="unanswerable" if unanswerable else INTENT_TYPE[intent],
                intent=intent,
                principal=principal,
                text=text,
                subject=subject,
                expected=expected,
                abstain_reason=reason,
                gold_answer=gold_out,
                accept=accept,  # also kept when access is refused, to detect disclosure
                gold_passages=gold_passages,
                hidden_answer=hidden,
            )
        )
    return out


def dump_jsonl(questions: list[Question]) -> bytes:
    lines = [json.dumps(asdict(q), sort_keys=True, separators=(",", ":")) for q in questions]
    return ("\n".join(lines) + "\n").encode("utf-8")


def load_jsonl(path: Path) -> list[Question]:
    return [Question(**json.loads(line)) for line in path.read_text("utf-8").splitlines() if line]


class SealError(RuntimeError):
    pass


def seal(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_seal(path: Path, seal_path: Path) -> None:
    expected = seal_path.read_text("utf-8").split()[0]
    actual = seal(path)
    if actual != expected:
        raise SealError(
            f"{path.name} does not match its seal: expected {expected[:12]}, got {actual[:12]}. "
            "The test split has been edited; regenerate it with `gqlab build` or restore it."
        )
