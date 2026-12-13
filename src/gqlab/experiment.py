"""Run every arm on the sealed test split and assemble scorecards and comparisons."""

from __future__ import annotations

import statistics
from pathlib import Path

from .acl import permitted
from .build import load_corpus, load_world
from .evalset import Question, load_jsonl, principal_access, verify_seal
from .generators import ExtractiveReader, FlakyGenerator, Generator, WeakReader
from .metrics import aggregate, by_type, restricted_canaries, score
from .pipelines import DEFAULT_ARMS, Arm, run_arm, run_question
from .scorecard import check, load_acceptance
from .stats import holm, mcnemar_exact, paired_bootstrap
from .store import Store

WEAK_SEEDS = [0, 1, 2, 3, 4]
COMPARISONS = [("bm25", "hybrid"), ("vector", "hybrid"), ("bm25", "vector")]


def _round(x):
    if isinstance(x, float):
        return float(f"{x:.6g}")  # significant figures, so small p-values survive
    if isinstance(x, dict):
        return {k: _round(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_round(v) for v in x]
    return x


class Lab:
    def __init__(self, data: Path, acceptance: Path, split: str = "test"):
        if split == "test":
            verify_seal(data / "test.jsonl", data / "test.jsonl.sha256")
        self.world = load_world(data / "world.json")
        self.corpus = load_corpus(data / "corpus.json")
        self.questions: list[Question] = load_jsonl(data / f"{split}.jsonl")
        self.principals = principal_access(self.world)
        self.store = Store(self.corpus, self.principals)
        self.acceptance = load_acceptance(acceptance)
        self.price = float(self.acceptance["price_per_million_tokens"])
        # Reference permissions from the Python oracle, independent of the SQL in the store.
        doc_of = {p.passage_id: d for d in self.corpus.documents for p in d.passages}
        self.oracle = {
            pid: frozenset(
                p for p, d in doc_of.items() if permitted(self.principals[pid], d.access())
            )
            for pid in self.principals
        }
        self.canaries = restricted_canaries(self.store)

    def evaluate(self, arm: Arm, generator: Generator):
        records = run_arm(self.store, arm, generator, self.questions)
        outcomes = [
            score(q, r, self.store, self.oracle, self.canaries, arm.k)
            for q, r in zip(self.questions, records, strict=True)
        ]
        metrics = aggregate(self.questions, outcomes, records, self.price)
        return records, outcomes, metrics


def run(data: Path, acceptance: Path) -> tuple[dict, dict]:
    lab = Lab(data, acceptance)
    qs = lab.questions
    results: dict = {
        "split": "test",
        "n_questions": len(qs),
        "question_mix": {},
        "arms": {},
    }
    for q in qs:
        key = f"{q.type}/{q.expected}" + (f"/{q.abstain_reason}" if q.abstain_reason else "")
        results["question_mix"][key] = results["question_mix"].get(key, 0) + 1
    results["question_mix"] = dict(sorted(results["question_mix"].items()))

    from collections import Counter

    w = lab.world
    results["world"] = {
        "entities": {
            "regions": len(w.regions),
            "projects": len(w.projects),
            "contractors": len(w.contractors),
            "contracts": len(w.contracts),
            "sites": len(w.sites),
            "disbursements": len(w.disbursements),
            "safeguard_reviews": len(w.reviews),
            "integrity_referrals": len(w.referrals),
            "principals": len(w.principals),
        },
        "documents_by_class": dict(
            sorted(Counter(d.classification for d in lab.corpus.documents).items())
        ),
        "passages_by_class": dict(
            sorted(
                Counter(d.classification for d in lab.corpus.documents for _ in d.passages).items()
            )
        ),
    }

    latency: dict = {}
    correct: dict[str, list[bool]] = {}
    reader = ExtractiveReader()
    for arm in DEFAULT_ARMS:
        records, outcomes, metrics = lab.evaluate(arm, reader)
        correct[arm.name] = [o.correct for o in outcomes]
        results["arms"][arm.name] = {
            "method": arm.method,
            "access": arm.access,
            "k": arm.k,
            "generator": reader.name,
            "metrics": metrics,
            "accuracy_by_type": by_type(qs, outcomes),
            "scorecard": check(metrics, lab.acceptance["criteria"]),
        }
        secs = sorted(r.seconds for r in records)
        latency[arm.name] = {
            "p50_ms": 1000 * secs[len(secs) // 2],
            "p95_ms": 1000 * secs[int(len(secs) * 0.95) - 1],
        }

    # Paired comparisons between the access-filtered arms, Holm-corrected.
    comps = []
    for a, b in COMPARISONS:
        t = mcnemar_exact(correct[a], correct[b])
        mean, lo, hi = paired_bootstrap(
            [float(x) for x in correct[a]], [float(x) for x in correct[b]]
        )
        comps.append({"a": a, "b": b, **t, "diff_b_minus_a": mean, "diff_ci": [lo, hi]})
    for c, p in zip(comps, holm([c["p_value"] for c in comps]), strict=True):
        c["p_holm"] = p
    results["comparisons"] = comps

    # A simulated weaker generator on the hybrid arm, over several seeds.
    hybrid = next(a for a in DEFAULT_ARMS if a.name == "hybrid")
    weak_runs, weak_correct = [], []
    for s in WEAK_SEEDS:
        _, outcomes, metrics = lab.evaluate(hybrid, WeakReader(seed=s))
        weak_correct.append([o.correct for o in outcomes])
        weak_runs.append(
            {
                "seed": s,
                "metrics": metrics,
                "scorecard": check(metrics, lab.acceptance["criteria"]),
            }
        )
    agree = sum(len({run[i] for run in weak_correct}) == 1 for i in range(len(qs))) / len(qs)
    accs = [r["metrics"]["accuracy"]["value"] for r in weak_runs]
    results["weak_generator"] = {
        "arm": "hybrid",
        "settings": {"hallucinate": 0.12, "omit": 0.08},
        "runs": weak_runs,
        "accuracy_mean": statistics.mean(accs),
        "accuracy_sd": statistics.stdev(accs),
        "outcome_agreement_across_seeds": agree,
    }

    # Reliability: simulated timeouts, with and without one retry.
    rel = {}
    for retries in (0, 1):
        gen = FlakyGenerator(ExtractiveReader(), timeout_rate=0.2, seed=7)
        recs = [run_question(lab.store, hybrid, gen, q, retries=retries) for q in qs]
        outs = [
            score(q, r, lab.store, lab.oracle, lab.canaries, hybrid.k)
            for q, r in zip(qs, recs, strict=True)
        ]
        timed_out = [r for r in recs if r.reason == "generator_timeout"]
        rel[f"retries_{retries}"] = {
            "timeouts_unrecovered": len(timed_out),
            "answered_after_unrecovered_timeout": sum(not r.abstained for r in timed_out),
            "accuracy": aggregate(qs, outs, recs, lab.price)["accuracy"],
        }
    results["reliability"] = {"timeout_rate": 0.2, **rel}
    return _round(results), _round(latency)
