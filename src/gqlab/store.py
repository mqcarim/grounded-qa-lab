"""Passage store: SQLite FTS5 (BM25), hashing-vector and learned-embedding cosine, and fusion.

The access rule is evaluated inside the retrieval query (`PERMITTED_SQL`), so a filtered search
never ranks a passage the principal cannot read. `acl.permitted` is the independent reference the
SQL is tested against.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .acl import PrincipalAccess
from .corpus import Corpus, Passage
from .embed import embed, embed_many

RRF_K = 60  # constant from Cormack, Clarke and Buettcher (2009)
CANDIDATES = 50  # per-branch depth before fusion

SCHEMA = """
CREATE TABLE docs (doc_id TEXT PRIMARY KEY, classification TEXT NOT NULL, project_id TEXT);
CREATE TABLE doc_allow (doc_id TEXT NOT NULL, principal_id TEXT NOT NULL);
CREATE TABLE doc_deny (doc_id TEXT NOT NULL, principal_id TEXT NOT NULL);
CREATE TABLE principal_group (principal_id TEXT NOT NULL, group_name TEXT NOT NULL);
CREATE TABLE principal_project (principal_id TEXT NOT NULL, project_id TEXT NOT NULL,
                                revoked INTEGER NOT NULL);
CREATE TABLE passages (rowid INTEGER PRIMARY KEY, passage_id TEXT UNIQUE NOT NULL,
                       doc_id TEXT NOT NULL REFERENCES docs(doc_id), text TEXT NOT NULL);
CREATE VIRTUAL TABLE passages_fts USING fts5(text, content='passages', content_rowid='rowid');
"""

# Rows of `docs d` the principal :pid may read. Mirrors acl.permitted rule by rule.
PERMITTED_SQL = """
NOT EXISTS (SELECT 1 FROM doc_deny x WHERE x.doc_id = d.doc_id AND x.principal_id = :pid)
AND (
  EXISTS (SELECT 1 FROM doc_allow a WHERE a.doc_id = d.doc_id AND a.principal_id = :pid)
  OR d.classification = 'public'
  OR (d.classification = 'internal' AND (
        (EXISTS (SELECT 1 FROM principal_project pp
                 WHERE pp.principal_id = :pid AND pp.project_id = d.project_id
                   AND pp.revoked = 0)
         AND NOT EXISTS (SELECT 1 FROM principal_project pr
                         WHERE pr.principal_id = :pid AND pr.project_id = d.project_id
                           AND pr.revoked = 1))
        OR EXISTS (SELECT 1 FROM principal_group g
                   WHERE g.principal_id = :pid AND g.group_name = 'portfolio')))
  OR (d.classification = 'restricted' AND
        EXISTS (SELECT 1 FROM principal_group g
                WHERE g.principal_id = :pid AND g.group_name = 'integrity'))
)
"""

STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "is", "was", "which", "what", "who", "how", "to",
    "for", "at", "by", "with", "under", "its", "it", "and", "or", "that", "this", "has",
    "been", "did", "does", "do", "be", "name", "state", "where", "much",
}  # fmt: skip

_TOKEN = re.compile(r"[A-Za-z0-9]+")


@dataclass(frozen=True)
class DenseIndex:
    """Learned passage embeddings in `Store.order` and a query embedder (both from the cache)."""

    matrix: np.ndarray
    query: Callable[[str], np.ndarray]


@dataclass(frozen=True)
class Hit:
    passage_id: str
    score: float
    rank: int


def fts_query(text: str) -> str:
    terms = [t.lower() for t in _TOKEN.findall(text)]
    terms = [t for t in dict.fromkeys(terms) if t not in STOPWORDS]
    return " OR ".join(f'"{t}"' for t in terms)


def rrf(rankings: list[list[str]], k: int = RRF_K) -> list[tuple[str, float]]:
    """Reciprocal rank fusion. Ties break on passage id so results are deterministic."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, pid in enumerate(ranking, start=1):
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-round(kv[1], 12), kv[0]))


class Store:
    def __init__(
        self,
        corpus: Corpus,
        principals: dict[str, PrincipalAccess],
        permitted_sql: str = PERMITTED_SQL,
        dense: DenseIndex | None = None,
    ):
        self.permitted_sql = permitted_sql
        self.dense = dense
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(SCHEMA)
        self._load(corpus, principals)
        self.passages: dict[str, Passage] = {p.passage_id: p for p in corpus.passages()}
        self.order = sorted(self.passages)
        self.matrix = embed_many([self.passages[pid].text for pid in self.order])
        self._perm_cache: dict[str, frozenset[str]] = {}
        self.work_units = 0

    def _load(self, corpus: Corpus, principals: dict[str, PrincipalAccess]) -> None:
        cur = self.db.cursor()
        for d in corpus.documents:
            cur.execute("INSERT INTO docs VALUES (?,?,?)", (d.doc_id, d.classification,
                                                             d.project_id))  # fmt: skip
            cur.executemany("INSERT INTO doc_allow VALUES (?,?)", [(d.doc_id, p) for p in d.allow])
            cur.executemany("INSERT INTO doc_deny VALUES (?,?)", [(d.doc_id, p) for p in d.deny])
            for p in d.passages:
                cur.execute(
                    "INSERT INTO passages (passage_id, doc_id, text) VALUES (?,?,?)",
                    (p.passage_id, p.doc_id, p.text),
                )
        for pr in principals.values():
            cur.executemany("INSERT INTO principal_group VALUES (?,?)",
                            [(pr.id, g) for g in pr.groups])  # fmt: skip
            rows = [(pr.id, p, 0) for p in pr.projects] + [(pr.id, p, 1) for p in pr.revoked]
            cur.executemany("INSERT INTO principal_project VALUES (?,?,?)", rows)
        cur.execute("INSERT INTO passages_fts(passages_fts) VALUES ('rebuild')")
        self.db.commit()

    def permitted_passages(self, principal_id: str) -> frozenset[str]:
        if principal_id not in self._perm_cache:
            sql = (
                "SELECT p.passage_id FROM passages p JOIN docs d ON d.doc_id = p.doc_id "
                f"WHERE {self.permitted_sql}"
            )
            rows = self.db.execute(sql, {"pid": principal_id}).fetchall()
            self._perm_cache[principal_id] = frozenset(r[0] for r in rows)
        return self._perm_cache[principal_id]

    def bm25(self, query: str, principal_id: str | None, k: int) -> list[Hit]:
        q = fts_query(query)
        if not q:
            return []
        acl = f"AND {self.permitted_sql}" if principal_id is not None else ""
        sql = f"""
            SELECT p.passage_id, bm25(passages_fts) AS s
            FROM passages_fts JOIN passages p ON p.rowid = passages_fts.rowid
            JOIN docs d ON d.doc_id = p.doc_id
            WHERE passages_fts MATCH :q {acl}
            ORDER BY s, p.passage_id LIMIT :k
        """
        rows = self.db.execute(sql, {"q": q, "pid": principal_id, "k": k}).fetchall()
        self.work_units += len(rows)
        return [Hit(pid, -s, i + 1) for i, (pid, s) in enumerate(rows)]

    def vector(self, query: str, principal_id: str | None, k: int) -> list[Hit]:
        return self._cosine(self.matrix, embed(query), principal_id, k, 9)

    def dense_search(self, query: str, principal_id: str | None, k: int) -> list[Hit]:
        if self.dense is None:
            raise ValueError("no learned-embedding index loaded (see `gqlab record`)")
        # Rounded to 6 places: recorded float32 vectors give the same ranking on every platform.
        return self._cosine(self.dense.matrix, self.dense.query(query), principal_id, k, 6)

    def _cosine(
        self, matrix: np.ndarray, q: np.ndarray, principal_id: str | None, k: int, digits: int
    ) -> list[Hit]:
        scores = np.round(matrix @ q, digits)
        if principal_id is None:
            idx = range(len(self.order))
        else:
            allowed = self.permitted_passages(principal_id)
            idx = [i for i, pid in enumerate(self.order) if pid in allowed]
        self.work_units += len(idx)
        ranked = sorted(idx, key=lambda i: (-scores[i], self.order[i]))[:k]
        return [Hit(self.order[i], float(scores[i]), r + 1) for r, i in enumerate(ranked)]

    def search(self, query: str, principal_id: str | None, k: int, method: str) -> list[Hit]:
        if method == "bm25":
            return self.bm25(query, principal_id, k)
        if method == "vector":
            return self.vector(query, principal_id, k)
        if method == "dense":
            return self.dense_search(query, principal_id, k)
        if method in ("hybrid", "hybrid_dense"):
            second = self.vector if method == "hybrid" else self.dense_search
            a = [h.passage_id for h in self.bm25(query, principal_id, CANDIDATES)]
            b = [h.passage_id for h in second(query, principal_id, CANDIDATES)]
            fused = rrf([a, b])[:k]
            return [Hit(pid, s, i + 1) for i, (pid, s) in enumerate(fused)]
        raise ValueError(f"unknown retrieval method: {method}")
