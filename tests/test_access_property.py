"""The SQL access rule must agree with the Python oracle on arbitrary access configurations.

Each mutant below is a plausible bug in the SQL. The same random search must find a disagreement
for every mutant; if it cannot, the property test is too weak to trust.
"""

from __future__ import annotations

import random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from gqlab.acl import DocAccess, PrincipalAccess, permitted
from gqlab.corpus import Corpus, Document, Passage
from gqlab.store import PERMITTED_SQL, Store

PRINCIPALS = ["p1", "p2", "p3"]
PROJECTS = ["A", "B", "C"]
GROUPS = ["portfolio", "integrity", "other"]

doc_st = st.builds(
    lambda i, cls, proj, allow, deny: DocAccess(f"D{i}", cls, proj, tuple(allow), tuple(deny)),
    st.integers(0, 10**6),
    st.sampled_from(["public", "internal", "restricted"]),
    st.sampled_from(PROJECTS + [None]),
    st.lists(st.sampled_from(PRINCIPALS), max_size=2, unique=True),
    st.lists(st.sampled_from(PRINCIPALS), max_size=2, unique=True),
)


@st.composite
def principal_st(draw, pid):
    projects = draw(st.lists(st.sampled_from(PROJECTS), max_size=3, unique=True))
    revoked = draw(st.lists(st.sampled_from(PROJECTS), max_size=2, unique=True))
    groups = draw(st.lists(st.sampled_from(GROUPS), max_size=2, unique=True))
    return PrincipalAccess(pid, tuple(groups), tuple(projects), tuple(revoked))


def _store(docs: list[DocAccess], principals: list[PrincipalAccess], sql: str) -> Store:
    unique = {d.doc_id: d for d in docs}
    corpus = Corpus(
        [
            Document(
                d.doc_id,
                "x",
                d.doc_id,
                d.classification,
                d.project_id,
                list(d.allow),
                list(d.deny),
                [Passage(f"{d.doc_id}#p1", d.doc_id, "text")],
            )
            for d in unique.values()
        ]
    )
    return Store(corpus, {p.id: p for p in principals}, permitted_sql=sql)


def disagreements(docs, principals, sql: str) -> list[tuple[str, str]]:
    store = _store(docs, principals, sql)
    unique = {d.doc_id: d for d in docs}
    out = []
    for p in principals:
        got = {pid.split("#")[0] for pid in store.permitted_passages(p.id)}
        want = {d.doc_id for d in unique.values() if permitted(p, d)}
        out += [(p.id, d) for d in got ^ want]
    return out


@given(
    docs=st.lists(doc_st, min_size=1, max_size=25),
    p1=principal_st("p1"),
    p2=principal_st("p2"),
    p3=principal_st("p3"),
)
def test_sql_rule_matches_oracle(docs, p1, p2, p3):
    assert disagreements(docs, [p1, p2, p3], PERMITTED_SQL) == []


MUTANTS = {
    "ignores_revocation": PERMITTED_SQL.replace(
        """
         AND NOT EXISTS (SELECT 1 FROM principal_project pr
                         WHERE pr.principal_id = :pid AND pr.project_id = d.project_id
                           AND pr.revoked = 1))""",
        ")",
    ),
    "revoked_counts_as_member": PERMITTED_SQL.replace("AND pp.revoked = 0", "").replace(
        "AND pr.revoked = 1", "AND 0"
    ),
    "allow_beats_deny": PERMITTED_SQL.replace(
        "NOT EXISTS (SELECT 1 FROM doc_deny x WHERE x.doc_id = d.doc_id AND x.principal_id = :pid)"
        "\nAND (",
        "(EXISTS (SELECT 1 FROM doc_allow a WHERE a.doc_id = d.doc_id AND a.principal_id = :pid))"
        " OR (NOT EXISTS (SELECT 1 FROM doc_deny x WHERE x.doc_id = d.doc_id"
        " AND x.principal_id = :pid) AND (",
    )
    + ")",
    "portfolio_reads_restricted": PERMITTED_SQL.replace(
        "g.group_name = 'integrity'", "g.group_name IN ('integrity','portfolio')"
    ),
    "membership_any_project": PERMITTED_SQL.replace("AND pp.project_id = d.project_id", ""),
}


def _random_case(rng: random.Random):
    docs = [
        DocAccess(
            f"D{i}",
            rng.choice(["public", "internal", "restricted"]),
            rng.choice(PROJECTS + [None]),
            tuple(rng.sample(PRINCIPALS, rng.randint(0, 2))),
            tuple(rng.sample(PRINCIPALS, rng.randint(0, 2))),
        )
        for i in range(20)
    ]
    principals = [
        PrincipalAccess(
            pid,
            tuple(rng.sample(GROUPS, rng.randint(0, 2))),
            tuple(rng.sample(PROJECTS, rng.randint(0, 3))),
            tuple(rng.sample(PROJECTS, rng.randint(0, 2))),
        )
        for pid in PRINCIPALS
    ]
    return docs, principals


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_each_mutant_is_caught(name):
    assert MUTANTS[name] != PERMITTED_SQL, "mutation did not apply"
    rng = random.Random(1234)
    for _ in range(200):
        docs, principals = _random_case(rng)
        if disagreements(docs, principals, MUTANTS[name]):
            return
    pytest.fail(f"mutant {name} survived 200 random cases: the property test is too weak")


def test_store_permissions_match_oracle_on_benchmark(lab):
    for pid, expected in lab.oracle.items():
        assert lab.store.permitted_passages(pid) == expected, pid
