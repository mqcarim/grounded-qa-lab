"""Generate the synthetic world, corpus and question splits, and seal the test split."""

from __future__ import annotations

import json
from pathlib import Path

from .corpus import Corpus, render_corpus
from .evalset import dump_jsonl, generate_questions, seal
from .world import World, generate_world

N_DEV = 200
N_TEST = 400


def _write_json(path: Path, data: dict) -> None:
    path.write_bytes((json.dumps(data, sort_keys=True, indent=1) + "\n").encode("utf-8"))


def build(out: Path, seed: int = 0, n_dev: int = N_DEV, n_test: int = N_TEST) -> dict[str, str]:
    out.mkdir(parents=True, exist_ok=True)
    world = generate_world(seed)
    corpus = render_corpus(world, seed)
    _write_json(out / "world.json", world.to_dict())
    _write_json(out / "corpus.json", corpus.to_dict())
    (out / "dev.jsonl").write_bytes(dump_jsonl(generate_questions(world, corpus, seed, "dev",
                                                                  n_dev)))  # fmt: skip
    (out / "test.jsonl").write_bytes(dump_jsonl(generate_questions(world, corpus, seed, "test",
                                                                   n_test)))  # fmt: skip
    digest = seal(out / "test.jsonl")
    (out / "test.jsonl.sha256").write_text(f"{digest}  test.jsonl\n", encoding="utf-8", newline="\n")
    return {"seed": str(seed), "test_sha256": digest}


def load_world(path: Path) -> World:
    from .world import (
        Contract,
        Contractor,
        Disbursement,
        IntegrityReferral,
        Principal,
        Project,
        Region,
        SafeguardReview,
        Site,
    )

    d = json.loads(path.read_text("utf-8"))
    tup = lambda xs: tuple(xs)  # noqa: E731
    return World(
        seed=d["seed"],
        regions=[Region(**x) for x in d["regions"]],
        projects=[Project(**x) for x in d["projects"]],
        contractors=[Contractor(**x) for x in d["contractors"]],
        contracts=[Contract(**x) for x in d["contracts"]],
        sites=[Site(**x) for x in d["sites"]],
        disbursements=[Disbursement(**x) for x in d["disbursements"]],
        reviews=[SafeguardReview(**x) for x in d["reviews"]],
        referrals=[IntegrityReferral(**x) for x in d["referrals"]],
        principals=[
            Principal(x["id"], tup(x["groups"]), tup(x["projects"]), tup(x["revoked"]))
            for x in d["principals"]
        ],
    )


def load_corpus(path: Path) -> Corpus:
    return Corpus.from_dict(json.loads(path.read_text("utf-8")))
