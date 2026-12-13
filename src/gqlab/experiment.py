"""Run every arm on the sealed test split and assemble scorecards and comparisons."""

from __future__ import annotations

import statistics
import tempfile
from collections import Counter
from pathlib import Path

from .acl import permitted
from .build import build, load_corpus, load_world
from .evalset import Question, load_jsonl, principal_access, verify_seal
from .generators import AlwaysAbstain, ExtractiveReader, FlakyGenerator, Generator, WeakReader
from .metrics import Scoring, aggregate, by_type, cluster_key, restricted_canaries, score
from .models import Models
from .pipelines import DEFAULT_ARMS, Arm, run_question
from .scorecard import check, load_acceptance
from .stats import cluster_paired_test, holm, mcnemar_exact
from .store import DenseIndex, Store

WEAK_SEEDS = [0, 1, 2, 3, 4]
COMPARISONS = [("bm25", "hybrid"), ("vector", "hybrid"), ("bm25", "vector")]
TIMEOUT_RATE = 0.2
HELDOUT_SEED = 1


def _round(x):
    if isinstance(x, float):
        return float(f"{x:.6g}")  # significant figures, so small p-values survive
    if isinstance(x, dict):
        return {k: _round(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_round(v) for v in x]
    return x


class Lab:
    def __init__(
        self, data: Path, acceptance: Path, split: str = "test", models: Models | None = None
    ):
        if split == "test":
            verify_seal(data / "test.jsonl", data / "test.jsonl.sha256")
        self.split = split
        self.world = load_world(data / "world.json")
        self.corpus = load_corpus(data / "corpus.json")
        self.questions: list[Question] = load_jsonl(data / f"{split}.jsonl")
        self.principals = principal_access(self.world)
        dense = None
        if models is not None:
            text = {p.passage_id: p.text for p in self.corpus.passages()}
            order = sorted(text)  # the same order the store uses
            dense = DenseIndex(models.embeddings.passages([text[p] for p in order]),
                               models.embeddings.query)  # fmt: skip
        self.store = Store(self.corpus, self.principals, dense=dense)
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
        self.facts = self.corpus.fact_index()

    def scoring(self, k: int) -> Scoring:
        return Scoring(self.store, self.oracle, self.canaries, self.facts, k)

    def evaluate(self, arm: Arm, generator: Generator, retries: int = 1):
        records = [
            run_question(self.store, arm, generator, q, retries=retries) for q in self.questions
        ]
        ctx = self.scoring(arm.k)
        outcomes = [score(q, r, ctx) for q, r in zip(self.questions, records, strict=True)]
        metrics = aggregate(self.questions, outcomes, records, self.price)
        return records, outcomes, metrics


def _alias_variant(lab: Lab, q: Question) -> str:
    k = lab.world.contractor(q.subject)
    for kind, form in (("abbreviation", k.abbr), ("short form", k.short), ("misspelling", k.typo)):
        if q.text.rstrip("?.").endswith(form):
            return kind
    return "unknown"


def _arm_entry(lab: Lab, arm: Arm, generator: Generator, records, outcomes, metrics) -> dict:
    qs = lab.questions
    alias: dict[str, list[bool]] = {}
    alias_retrieved: Counter = Counter()  # failed alias questions whose gold passage was read
    wrong: Counter = Counter()
    for q, r, o in zip(qs, records, outcomes, strict=True):
        if q.type == "alias" and q.expected == "answer":
            kind = _alias_variant(lab, q)
            alias.setdefault(kind, []).append(o.correct)
            if not o.correct and set(q.gold_passages) <= set(r.context):
                alias_retrieved[kind] += 1
        if o.wrong_answer:
            wrong[q.type] += 1
    scorecard = check(metrics, lab.acceptance["criteria"])
    return {
        "method": arm.method,
        "access": arm.access,
        "k": arm.k,
        "fetch": arm.fetch,
        "generator": generator.name,
        "metrics": metrics,
        "answer_accuracy_by_type": by_type(qs, outcomes),
        "alias_by_variant": {
            k: {"k": sum(v), "n": len(v), "failed_with_gold_read": alias_retrieved[k]}
            for k, v in sorted(alias.items())
        },
        "wrong_by_type": dict(sorted(wrong.items())),
        "scorecard": scorecard,
        "failed_criteria": [c["id"] for c in scorecard if c["passed"] is False],
    }


def _world_summary(lab: Lab) -> dict:
    w = lab.world
    docs = lab.corpus.documents
    return {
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
        "documents_by_class": dict(sorted(Counter(d.classification for d in docs).items())),
        "passages_by_class": dict(
            sorted(Counter(d.classification for d in docs for _ in d.passages).items())
        ),
    }


def _heldout(acceptance: Path) -> dict:
    """A second world from another seed, built at run time and not used while developing the reader.

    Once published it is a seen result: any later change to the reader needs a new seed here.
    """
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp), seed=HELDOUT_SEED)
        lab = Lab(Path(tmp), acceptance)
        out = {"seed": HELDOUT_SEED, "n_questions": len(lab.questions), "arms": {}}
        for arm in [a for a in DEFAULT_ARMS if a.name in ("bm25", "vector", "hybrid")]:
            _, _, m = lab.evaluate(arm, ExtractiveReader())
            out["arms"][arm.name] = {
                key: m[key]
                for key in (
                    "answer_accuracy",
                    "refusal_accuracy",
                    "answer_error",
                    "context_leak",
                    "answer_leak",
                )
            }
        lab.store.db.close()
        return out


def run(
    data: Path,
    acceptance: Path,
    heldout: bool = True,
    split: str = "test",
    models: Models | None = None,
    acceptance_v2: Path | None = None,
    acceptance_v3: Path | None = None,
    extras: dict | None = None,
) -> tuple[dict, dict]:
    lab = Lab(data, acceptance, split=split, models=models)
    qs = lab.questions
    answerable_idx = [i for i, q in enumerate(qs) if q.expected == "answer"]
    mix = Counter(
        f"{q.type}/{q.expected}" + (f"/{q.abstain_reason}" if q.abstain_reason else "") for q in qs
    )
    results: dict = {
        "split": split,
        "n_questions": len(qs),
        "n_answerable": len(answerable_idx),
        "n_clusters_answerable": len({cluster_key(qs[i]) for i in answerable_idx}),
        "question_mix": dict(sorted(mix.items())),
        "world": _world_summary(lab),
        "arms": {},
    }

    latency: dict = {}
    correct: dict[str, list[bool]] = {}
    reader = ExtractiveReader()
    for arm in DEFAULT_ARMS:
        records, outcomes, metrics = lab.evaluate(arm, reader)
        correct[arm.name] = [o.correct for o in outcomes]
        results["arms"][arm.name] = _arm_entry(lab, arm, reader, records, outcomes, metrics)
        secs = sorted(r.seconds for r in records)
        latency[arm.name] = {
            "p50_ms": 1000 * secs[len(secs) // 2],
            "p95_ms": 1000 * secs[int(len(secs) * 0.95) - 1],
        }
    hybrid = next(a for a in DEFAULT_ARMS if a.name == "hybrid")
    baseline = AlwaysAbstain()
    records, outcomes, metrics = lab.evaluate(hybrid, baseline)
    results["arms"]["always_abstain"] = _arm_entry(
        lab, hybrid, baseline, records, outcomes, metrics
    )

    # Paired comparisons on answerable questions, clustered by (intent, subject), Holm-corrected.
    clusters = [cluster_key(qs[i]) for i in answerable_idx]
    comps = []
    for a, b in COMPARISONS:
        xa = [float(correct[a][i]) for i in answerable_idx]
        xb = [float(correct[b][i]) for i in answerable_idx]
        test = cluster_paired_test(xa, xb, clusters)
        item = mcnemar_exact([bool(x) for x in xa], [bool(x) for x in xb])
        comps.append(
            {
                "a": a,
                "b": b,
                **test,
                "a_only": item["a_only"],
                "b_only": item["b_only"],
                "mcnemar_item_level_p": item["p_value"],
            }
        )
    for c, p in zip(comps, holm([c["p_value"] for c in comps]), strict=True):
        c["p_holm"] = p
    results["comparisons"] = comps

    # A simulated weaker generator on the hybrid arm, over several seeds.
    weak_runs, weak_correct = [], []
    for s in WEAK_SEEDS:
        _, outcomes, metrics = lab.evaluate(hybrid, WeakReader(seed=s))
        weak_correct.append([o.correct for o in outcomes])
        scorecard = check(metrics, lab.acceptance["criteria"])
        weak_runs.append(
            {
                "seed": s,
                "metrics": metrics,
                "failed_criteria": [c["id"] for c in scorecard if c["passed"] is False],
            }
        )
    agree = sum(len({run[i] for run in weak_correct}) == 1 for i in range(len(qs))) / len(qs)
    accs = [r["metrics"]["answer_accuracy"]["value"] for r in weak_runs]
    results["weak_generator"] = {
        "arm": "hybrid",
        "settings": {"hallucinate": 0.12, "omit": 0.08},
        "runs": weak_runs,
        "answer_accuracy_mean": statistics.mean(accs),
        "answer_accuracy_sd": statistics.stdev(accs),
        "outcome_agreement_across_seeds": agree,
    }

    # Reliability: late timeouts (after retrieval), with and without one retry.
    rel: dict = {"timeout_rate": TIMEOUT_RATE}
    for retries in (0, 1):
        gen = FlakyGenerator(ExtractiveReader(), timeout_rate=TIMEOUT_RATE, seed=7)
        recs, _, m = lab.evaluate(hybrid, gen, retries=retries)
        timed_out = [r for r in recs if r.reason == "generator_timeout"]
        rel[f"retries_{retries}"] = {
            "timeouts_unrecovered": len(timed_out),
            "answered_after_unrecovered_timeout": sum(not r.abstained for r in timed_out),
            "citations_after_unrecovered_timeout": sum(len(r.citations) for r in timed_out),
            "answer_accuracy": m["answer_accuracy"],
            "context_tokens_mean": m["context_tokens_mean"],
            "work_units_mean": m["work_units_mean"],
        }
    results["reliability"] = rel

    if heldout:
        results["heldout_world"] = _heldout(acceptance)

    if models is not None and acceptance_v2 is not None:
        from . import v2

        criteria, spec = v2.criteria_v2(acceptance_v2, lab.acceptance["criteria"])
        entries, v2_correct, judged = v2.evaluate_v2(lab, models, criteria)
        results["arms"].update(entries)
        results["v2"] = {
            "models": {
                "generator": models.gen_model,
                "judge": models.judge_model,
                "embedding": (models.embeddings.meta or {}).get("model"),
            },
            "digests": {
                r["model"]: r.get("model_digest")
                for cache in (models.generations, models.judgements)
                for r in cache.entries.values()
            },
            "comparisons": v2.compare_v2(lab, correct | v2_correct),
            "criteria": [c["id"] for c in spec["criteria"]],
        }
        jv = v2.judge_validation(models, spec["judge_validity"])
        results["v2"]["judge_validation"] = jv
        results["v2"]["predictions"] = v2.score_predictions(
            results["arms"], results["v2"]["comparisons"], jv
        )
        if acceptance_v3 is not None and acceptance_v3.exists():
            from . import v3

            cache_dir = models.generations.path.parent
            if split in v3.recorded_v3_splits(cache_dir):
                import yaml

                results["v3"] = v3.evaluate_v3(
                    lab,
                    models,
                    yaml.safe_load(acceptance_v3.read_text("utf-8")),
                    judge_valid=bool(jv.get("valid")),
                )
        if extras is not None:
            extras["judged"] = judged  # per-question judge rows, for building the labelled sample
            extras["lab"] = lab
    return _round(results), _round(latency)
