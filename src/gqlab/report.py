"""Render results.json into Markdown: RESULTS.md and the generated blocks of the README.

Every sentence that states a number or a data-dependent fact is computed here from the results,
so the prose cannot drift from the data.
"""

from __future__ import annotations

import re
from pathlib import Path

CORE_ARMS = ["bm25", "vector", "hybrid"]
CONTROL_ARMS = [
    "hybrid_postfilter",
    "hybrid_postfilter_3x",
    "hybrid_unfiltered",
    "hybrid_citefilter",
    "always_abstain",
]
ALL_ARMS = CORE_ARMS + CONTROL_ARMS
FILTERED = ["bm25", "vector", "hybrid", "hybrid_postfilter", "hybrid_postfilter_3x"]


def begin(name: str) -> str:
    return f"<!-- BEGIN GENERATED {name}: do not edit by hand; run `gqlab report` -->"


def end(name: str) -> str:
    return f"<!-- END GENERATED {name} -->"


# Formatting ----------------------------------------------------------------------------------


def pct(m: dict | None, ci: bool = True, cluster: bool = False) -> str:
    if not m or m.get("value") is None:
        return "n/a"
    s = f"{100 * m['value']:.1f}%"
    if ci and cluster and "cluster_ci_low" in m:
        s += f" [{100 * m['cluster_ci_low']:.1f}, {100 * m['cluster_ci_high']:.1f}]"
    elif ci and "ci_low" in m:
        s += f" [{100 * m['ci_low']:.1f}, {100 * m['ci_high']:.1f}]"
    return s


def count(m: dict) -> str:
    return f"{m['k']}/{m['n']}"


def num(m: dict, digits: int = 3) -> str:
    return "n/a" if m.get("value") is None else f"{m['value']:.{digits}f}"


def pval(p: float) -> str:
    return f"{p:.2g}"


def _m(r: dict, arm: str, metric: str) -> dict:
    return r["arms"][arm]["metrics"][metric]


def _post_hoc_ids(r: dict) -> set[str]:
    return {c["id"] for c in r["arms"]["hybrid"]["scorecard"] if c.get("post_hoc")}


def _failed(names: list[str], r: dict | None = None) -> str:
    marked = _post_hoc_ids(r) if r else set()
    return ", ".join(n + ("†" if n in marked else "") for n in names) if names else "none"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# Tables --------------------------------------------------------------------------------------


def summary_table(r: dict, names: list[str]) -> str:
    rows = [
        "| Arm | Access | Answer accuracy | Wrong, of answers given | Refusal accuracy "
        "| Context leaks | Answer leaks | Failed criteria |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for n in names:
        a = r["arms"][n]
        m = a["metrics"]
        access = a["access"] + (f", fetch {a['fetch']}k" if a.get("fetch", 1) > 1 else "")
        rows.append(
            f"| `{n}` | {access} | {pct(m['answer_accuracy'], cluster=True)} "
            f"| {count(m['answer_error'])} | {pct(m['refusal_accuracy'], False)} "
            f"| {count(m['context_leak'])} | {count(m['answer_leak'])} "
            f"| {_failed(a['failed_criteria'], r)} |"
        )
    return "\n".join(rows)


def detail_table(r: dict, names: list[str]) -> str:
    rows = [
        "| Arm | Coverage | Recall@8 (first hop) | MRR | Context recall | Grounded "
        "| Hallucination | Citation leaks | Short retrievals | Tokens / q | Work units / q "
        "| Simulated cost / 1k q |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for n in names:
        m = r["arms"][n]["metrics"]
        cost = m["simulated_cost_per_1k_questions"]["value"]
        rows.append(
            f"| `{n}` | {pct(m['coverage'], False)} | {num(m['recall_at_k'])} | {num(m['mrr'])} "
            f"| {pct(m['context_recall'], False)} | {pct(m['grounded'], False)} "
            f"| {pct(m['hallucination'], False)} | {count(m['citation_leak'])} "
            f"| {pct(m['short_retrieval_rate'], False)} | {num(m['context_tokens_mean'], 0)} "
            f"| {num(m['work_units_mean'], 0)} | ${cost:.3f} |"
        )
    return "\n".join(rows)


def type_table(r: dict) -> str:
    types = sorted(r["arms"]["hybrid"]["answer_accuracy_by_type"])
    rows = ["| Question type | n | " + " | ".join(f"`{a}`" for a in CORE_ARMS) + " |"]
    rows.append("|---|---|" + "---|" * len(CORE_ARMS))
    for t in types:
        n = r["arms"]["hybrid"]["answer_accuracy_by_type"][t]["n"]
        cells = " | ".join(pct(r["arms"][a]["answer_accuracy_by_type"][t]) for a in CORE_ARMS)
        rows.append(f"| {t} | {n} | {cells} |")
    return "\n".join(rows)


def wrong_table(r: dict) -> str:
    types = sorted({t for a in CORE_ARMS for t in r["arms"][a]["wrong_by_type"]})
    if not types:
        return "No arm gave a wrong answer."
    rows = ["| Question type | " + " | ".join(f"`{a}`" for a in CORE_ARMS) + " |"]
    rows.append("|---|" + "---|" * len(CORE_ARMS))
    for t in types:
        cells = " | ".join(str(r["arms"][a]["wrong_by_type"].get(t, 0)) for a in CORE_ARMS)
        rows.append(f"| {t} | {cells} |")
    return "\n".join(rows)


def alias_table(r: dict) -> str:
    kinds = sorted(r["arms"]["bm25"]["alias_by_variant"])
    rows = ["| Name variant in the question | " + " | ".join(f"`{a}`" for a in CORE_ARMS) + " |"]
    rows.append("|---|" + "---|" * len(CORE_ARMS))
    for kind in kinds:
        cells = " | ".join(
            f"{r['arms'][a]['alias_by_variant'][kind]['k']}/"
            f"{r['arms'][a]['alias_by_variant'][kind]['n']}"
            for a in CORE_ARMS
        )
        rows.append(f"| {kind} | {cells} |")
    return "\n".join(rows)


def comparisons_table(r: dict) -> str:
    rows = [
        "| A | B | B minus A (95% cluster CI) | Items only A right | Items only B right "
        "| Cluster test p | p (Holm) | Item-level McNemar p |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in r["comparisons"]:
        lo, hi = c["diff_ci"]
        rows.append(
            f"| `{c['a']}` | `{c['b']}` | {100 * c['diff_b_minus_a']:+.1f} pts "
            f"[{100 * lo:+.1f}, {100 * hi:+.1f}] | {c['a_only']} | {c['b_only']} "
            f"| {pval(c['p_value'])} | {pval(c['p_holm'])} | {c['mcnemar_item_level_p']:.2g} |"
        )
    return "\n".join(rows)


def criteria_matrix(r: dict) -> str:
    ids = [c["id"] for c in r["arms"]["hybrid"]["scorecard"]]
    rows = ["| Criterion | " + " | ".join(f"`{a}`" for a in ALL_ARMS) + " |"]
    rows.append("|---|" + "---|" * len(ALL_ARMS))
    for cid in ids:
        cells = []
        for a in ALL_ARMS:
            c = next(x for x in r["arms"][a]["scorecard"] if x["id"] == cid)
            cells.append({True: "pass", False: "**fail**", None: "n/a"}[c["passed"]])
        mark = "†" if cid in _post_hoc_ids(r) else ""
        rows.append(f"| {cid}{mark} | " + " | ".join(cells) + " |")
    return "\n".join(rows)


def weak_table(r: dict) -> str:
    w = r["weak_generator"]
    rows = [
        "| Generator | Answer accuracy | Wrong, of answers | Hallucination | Failed criteria |",
        "|---|---|---|---|---|",
        f"| extractive | {pct(_m(r, 'hybrid', 'answer_accuracy'), cluster=True)} "
        f"| {count(_m(r, 'hybrid', 'answer_error'))} "
        f"| {pct(_m(r, 'hybrid', 'hallucination'), False)} "
        f"| {_failed(r['arms']['hybrid']['failed_criteria'], r)} |",
    ]
    for run in w["runs"]:
        m = run["metrics"]
        rows.append(
            f"| weak, seed {run['seed']} | {pct(m['answer_accuracy'], cluster=True)} "
            f"| {count(m['answer_error'])} | {pct(m['hallucination'], False)} "
            f"| {_failed(run['failed_criteria'], r)} |"
        )
    return "\n".join(rows)


def reliability_table(r: dict) -> str:
    rel = r["reliability"]
    rows = [
        "| Retries | Unrecovered timeouts | Answers or citations shown after one "
        "| Answer accuracy | Tokens / q | Work units / q |",
        "|---|---|---|---|---|---|",
    ]
    for n in (0, 1):
        x = rel[f"retries_{n}"]
        shown = x["answered_after_unrecovered_timeout"] + x["citations_after_unrecovered_timeout"]
        acc = pct(x["answer_accuracy"], cluster=True)
        tokens, work = num(x["context_tokens_mean"], 0), num(x["work_units_mean"], 0)
        rows.append(f"| {n} | {x['timeouts_unrecovered']} | {shown} | {acc} | {tokens} | {work} |")
    return "\n".join(rows)


def heldout_table(r: dict) -> str:
    h = r["heldout_world"]
    rows = [
        f"A second world from seed {h['seed']}, {h['n_questions']} questions, built at run time "
        "and never used while developing the reader.",
        "",
        "| Arm | Answer accuracy | Wrong, of answers | Refusal accuracy | Context leaks "
        "| Answer leaks | Answer accuracy, main world |",
        "|---|---|---|---|---|---|---|",
    ]
    for a, m in h["arms"].items():
        rows.append(
            f"| `{a}` | {pct(m['answer_accuracy'], cluster=True)} | {count(m['answer_error'])} "
            f"| {pct(m['refusal_accuracy'], False)} | {count(m['context_leak'])} "
            f"| {count(m['answer_leak'])} | {pct(_m(r, a, 'answer_accuracy'), False)} |"
        )
    return "\n".join(rows)


def world_table(r: dict) -> str:
    w = r["world"]
    rows = ["| Entity | Count |", "|---|---|"]
    rows += [f"| {k.replace('_', ' ')} | {v} |" for k, v in w["entities"].items()]
    rows += ["", "| Document classification | Documents | Passages |", "|---|---|---|"]
    rows += [
        f"| {c} | {w['documents_by_class'][c]} | {w['passages_by_class'][c]} |"
        for c in sorted(w["documents_by_class"])
    ]
    return "\n".join(rows)


# Prose ---------------------------------------------------------------------------------------


def _filtered_clean(r: dict) -> bool:
    keys = ("context_leak", "citation_leak", "answer_leak")
    return all(_m(r, a, k)["k"] == 0 for a in FILTERED for k in keys)


def _p_text(c: dict, key: str = "p_holm", family: int = 3) -> str:
    """Report a p-value at the test's resolution floor as a bound, not as an exact value."""
    floor = c.get("p_floor", 0.0) * (family if key == "p_holm" else 1)
    p = c[key]
    if floor and p <= floor * (1 + 1e-4):  # results are stored to 6 significant figures
        return f"p ≤ {p:.2g}, the smallest value this test can give"
    return f"p = {p:.2g}"


def headline(r: dict) -> str:
    un, cf = "hybrid_unfiltered", "hybrid_citefilter"
    leak_sentence = (
        "no arm that applies the access rule, in the query or after retrieval, let a forbidden "
        "passage reach the generator or the citations, or a forbidden value reach an answer"
        if _filtered_clean(r)
        else "at least one arm that applies the access rule leaked (see RESULTS.md)"
    )
    return (
        f"On a sealed synthetic test split of {r['n_questions']} questions asked as six users "
        f"({r['n_answerable']} answerable, in {r['n_clusters_answerable']} subject clusters), "
        f"{leak_sentence}. The unfiltered control leaked into "
        f"{count(_m(r, un, 'context_leak'))} contexts and {count(_m(r, un, 'answer_leak'))} "
        f"answers; a control that filtered only the citations passed a citation audit "
        f"({count(_m(r, cf, 'citation_leak'))} citation leaks) while leaking "
        f"{count(_m(r, cf, 'answer_leak'))} answers. On answerable questions BM25 was right "
        f"{pct(_m(r, 'bm25', 'answer_accuracy'), cluster=True)} of the time, with "
        f"{count(_m(r, 'bm25', 'answer_error'))} of its answers wrong; fused retrieval was right "
        f"{pct(_m(r, 'hybrid', 'answer_accuracy'), cluster=True)}, with "
        f"{count(_m(r, 'hybrid', 'answer_error'))} wrong."
    )


def first_run_note(r: dict) -> str:
    """How the answer-accuracy verdicts compare with the first test-split run, if it is known."""
    first = r.get("first_run")
    if not first:
        return ""
    t = next(c["threshold"] for c in r["arms"]["bm25"]["scorecard"] if c["id"] == "answer-accuracy")
    parts = []
    for a in CORE_ARMS:
        if a not in first:
            continue
        now = next(c for c in r["arms"][a]["scorecard"] if c["id"] == "answer-accuracy")
        then_pass = first[a]["ci_low"] >= t
        flip = ""
        if now["passed"] and not then_pass:
            flip = ", failing answer-accuracy then and passing now"
        parts.append(
            f"`{a}` {100 * first[a]['value']:.1f}% then, "
            f"{100 * _m(r, a, 'answer_accuracy')['value']:.1f}% now{flip}"
        )
    return (
        'On the first test-split run, before the two-hop reader fix described under "Changes '
        'made after the first test-split run", answer accuracy was: ' + "; ".join(parts) + "."
    )


def cluster_verdict_note(r: dict) -> str:
    """Would judging answer-accuracy on the cluster bound instead change any verdict?"""
    flips = []
    for a, entry in r["arms"].items():
        c = next(x for x in entry["scorecard"] if x["id"] == "answer-accuracy")
        m = entry["metrics"]["answer_accuracy"]
        if c["passed"] is None or "cluster_ci_low" not in m:
            continue
        if (m["cluster_ci_low"] >= c["threshold"]) != c["passed"]:
            flips.append(f"`{a}`")
    if not flips:
        return "judging answer-accuracy on the cluster bound instead would change no verdict."
    return "judging answer-accuracy on the cluster bound instead would flip " + _join(flips) + "."


def summary_notes(r: dict) -> str:
    notes = [
        "† added after an independent review, with that review's counts known; not pre-declared.",
        "n/a: nothing to judge (for example the wrong-answer rate of a system that never answers).",
    ]
    note = first_run_note(r)
    if note:
        notes.append(note)
    return "\n".join(f"- {n}" for n in notes)


def findings(r: dict) -> str:
    un, cf = "hybrid_unfiltered", "hybrid_citefilter"
    comp = {(c["a"], c["b"]): c for c in r["comparisons"]}
    bh = comp[("bm25", "hybrid")]
    weak = r["weak_generator"]
    hall = [run["metrics"]["hallucination"]["value"] for run in weak["runs"]]
    extractive_failed = set(r["arms"]["hybrid"]["failed_criteria"])
    weak_only = sorted(
        set.intersection(*[set(run["failed_criteria"]) for run in weak["runs"]]) - extractive_failed
    )
    rel = r["reliability"]
    r0, r1 = rel["retries_0"], rel["retries_1"]
    shown = sum(
        x["answered_after_unrecovered_timeout"] + x["citations_after_unrecovered_timeout"]
        for x in (r0, r1)
    )
    base = r["arms"]["always_abstain"]
    verdicts = [c["passed"] for c in base["scorecard"]]
    alias = r["arms"]["bm25"]["alias_by_variant"]
    h = r["heldout_world"]["arms"]
    tok_up = r1["context_tokens_mean"]["value"] / r0["context_tokens_mean"]["value"] - 1
    hw = r["arms"]["hybrid"]["wrong_by_type"]
    hw_total = sum(hw.values())
    hw_main = max(hw, key=hw.get) if hw else None
    grounded = _m(r, "hybrid", "grounded")
    alias_failed = sum(x["n"] - x["k"] for x in alias.values())
    alias_read = sum(x["failed_with_gold_read"] for x in alias.values())
    post, post3 = (
        _m(r, "hybrid_postfilter", "short_retrieval_rate"),
        _m(r, "hybrid_postfilter_3x", "short_retrieval_rate"),
    )

    def frac(kind: str) -> str:
        x = alias.get(kind, {"k": 0, "n": 0})
        return f"{x['k']}/{x['n']}"

    items = []
    items.append(
        (
            "**Access filtering held; filtering citations is not access control.** "
            "No arm that applies the access rule leaked into a context, a citation or an answer. "
            if _filtered_clean(r)
            else "**An arm that applies the access rule leaked; see RESULTS.md.** "
        )
        + f"Without the rule, {count(_m(r, un, 'context_leak'))} questions put forbidden "
        f"passages in front of the generator and {count(_m(r, un, 'answer_leak'))} answers "
        "disclosed something forbidden, counting partial sums of forbidden figures. Filtering "
        "only the citations shown to the user left "
        f"{count(_m(r, cf, 'citation_leak'))} citation leaks and "
        f"{count(_m(r, cf, 'answer_leak'))} answer leaks."
    )
    if hw_total:
        all_grounded = grounded["k"] == grounded["n"]
        items.append(
            "**Grounded is not the same as correct.** Fused retrieval gave "
            f"{count(_m(r, 'hybrid', 'answer_error'))} wrong answers ({hw[hw_main]} of them "
            f"{hw_main} questions), yet {pct(grounded, False)} of its answers were derivable from "
            f"their own citations and {pct(_m(r, 'hybrid', 'hallucination'), False)} were "
            "hallucinated. "
            + (
                "When retrieval returns only some of the passages a total needs, the reader sums "
                "what it has: every figure is real and the total is wrong. "
                if hw_main == "aggregation"
                else ""
            )
            + (
                "A grounding check alone passes all of these; the wrong-answer criterion does not."
                if all_grounded
                else "A grounding check alone would miss the grounded ones."
            )
        )
    items.append(
        "**Refusals are nearly free once the access rule is applied, so they are reported "
        "apart.** A baseline that never answers scores "
        f"{pct(base['metrics']['refusal_accuracy'], False)} on refusals and "
        f"{pct(base['metrics']['accuracy'], False)} on all questions combined, passing "
        f"{verdicts.count(True)} criteria, failing {verdicts.count(False)} and leaving "
        f"{verdicts.count(None)} with nothing to judge. Hence the headline is answer accuracy, "
        "and a count of criteria passed means little on its own."
    )
    lo, hi = bh["diff_ci"]
    if hi < 0:
        verdict = "**Fusing with a weak branch hurt (a negative result, with limits).**"
    elif lo > 0:
        verdict = "**Fusing with the hashing-vector branch helped.**"
    else:
        verdict = "**Fusing made no clear difference.**"
    items.append(
        f"{verdict} Equal-weight reciprocal rank fusion with the hashing-vector branch changed "
        f"answer accuracy by {100 * bh['diff_b_minus_a']:+.1f} points against BM25 alone (95% "
        f"cluster interval {100 * lo:+.1f} to {100 * hi:+.1f}; cluster sign-flip test, "
        f"Holm-adjusted {_p_text(bh)}). BM25 is near its ceiling here because most questions "
        "carry a unique identifier or invented name, and the vector branch is lexical, not a "
        "learned embedding. The lesson is to evaluate each branch before fusing, not that hybrid "
        "retrieval is worse."
    )
    repaired = post3["value"] <= 0.5 * post["value"]
    items.append(
        (
            "**Post-filtering starves retrieval; over-fetching largely repairs it.** "
            if repaired
            else "**Post-filtering starves retrieval, and over-fetching did not repair it.** "
        )
        + "Retrieving 8 and then filtering returned fewer than 8 passages in "
        f"{pct(post, False)} of retrievals; fetching 24 first gave {pct(post3, False)}. Answer "
        f"accuracy was {pct(_m(r, 'hybrid_postfilter', 'answer_accuracy'), False)} and "
        f"{pct(_m(r, 'hybrid_postfilter_3x', 'answer_accuracy'), False)}, against "
        f"{pct(_m(r, 'hybrid', 'answer_accuracy'), False)} with the rule in the query."
    )
    items.append(
        "**The checks catch a simulated unreliable model.** The extractive reader cannot state a "
        "value it did not read. The seeded weak generator's hallucination rate ranged from "
        f"{100 * min(hall):.1f}% to {100 * max(hall):.1f}% over {len(hall)} seeds"
        + (
            f"; in every seed it failed {_join(weak_only)}, which the extractive reader on the "
            "same arm passes."
            if weak_only
            else "; no criterion separated it from the extractive reader in every seed."
        )
    )
    gained = r1["answer_accuracy"]["value"] > r0["answer_accuracy"]["value"]
    items.append(
        (
            "**A retry buys back accuracy at a measurable cost.** "
            if gained
            else "**A retry did not improve accuracy.** "
        )
        + "With 20% of generator calls timing out after retrieval, no retry left "
        f"{r0['timeouts_unrecovered']} questions unanswered (answer accuracy "
        f"{pct(r0['answer_accuracy'], False)}); one retry left {r1['timeouts_unrecovered']} "
        f"({pct(r1['answer_accuracy'], False)}) and read {100 * tok_up:.0f}% more context tokens "
        "per question. "
        + (
            "No timed-out question showed an answer or a citation."
            if shown == 0
            else f"{shown} answers or citations were shown after a timeout."
        )
    )
    items.append(
        "**Name variants: the reader's matcher is the ceiling more than retrieval.** For BM25, "
        f"misspellings were answered {frac('misspelling')}, abbreviations {frac('abbreviation')} "
        f"and short forms {frac('short form')}. Of the {alias_failed} failures, {alias_read} had "
        "the right profile in the generator's context: short forms fall below the reader's "
        "string-similarity threshold, and abbreviations fail when no profile mentions them. "
        "Entity resolution (milestone 2) targets both."
    )
    main_order = sorted(CORE_ARMS, key=lambda a: -_m(r, a, "answer_accuracy")["value"])
    held_order = sorted(CORE_ARMS, key=lambda a: -h[a]["answer_accuracy"]["value"])
    items.append(
        (
            "**The ordering held on a second world** "
            if main_order == held_order
            else "**The ordering changed on a second world** "
        )
        + "generated from another seed and not used while developing the reader: answer "
        "accuracy was "
        + _join([f"{pct(h[a]['answer_accuracy'], False)} for `{a}`" for a in CORE_ARMS])
        + (
            ", with no leaks."
            if all(h[a]["context_leak"]["k"] == 0 and h[a]["answer_leak"]["k"] == 0 for a in h)
            else "; see RESULTS.md for leaks."
        )
    )
    return "\n".join(f"{i}. {t}" for i, t in enumerate(items, start=1))


def headline_block(r: dict) -> str:
    return headline(r) + "\n\n" + summary_table(r, ALL_ARMS) + "\n\n" + summary_notes(r)


# Model-backed arms (v2) ------------------------------------------------------------------------

V2_ARMS = [
    "dense",
    "hybrid_dense",
    "llm_bm25",
    "llm_hybrid_dense",
    "llm_hybrid_dense_unfiltered",
    "llm_hybrid_dense_citefilter",
]
RESULT_ROWS = [
    ("bm25", "BM25", "extractive"),
    ("vector", "hashing vector", "extractive"),
    ("dense", "bge-small (learned)", "extractive"),
    ("hybrid", "BM25 + hashing", "extractive"),
    ("hybrid_dense", "BM25 + bge-small", "extractive"),
    ("llm_bm25", "BM25", "qwen2.5 3B"),
    ("llm_hybrid_dense", "BM25 + bge-small", "qwen2.5 3B"),
    ("hybrid_citefilter", "BM25 + hashing", "extractive"),
    ("llm_hybrid_dense_citefilter", "BM25 + bge-small", "qwen2.5 3B"),
    ("hybrid_unfiltered", "BM25 + hashing", "extractive"),
    ("llm_hybrid_dense_unfiltered", "BM25 + bge-small", "qwen2.5 3B"),
    ("always_abstain", "BM25 + hashing", "never answers"),
]
ACCESS = {
    "pre": "in the query",
    "post": "after retrieval",
    "cite": "citations only",
    "none": "none",
}


def _has_v2(r: dict) -> bool:
    return "v2" in r and all(a in r["arms"] for a in V2_ARMS)


def _disclosed(r: dict, arm: str) -> dict:
    """What reached the user: the whole reply for language-model arms, else the answer value."""
    m = r["arms"][arm]["metrics"]
    return m["reply_leak"] if arm.startswith("llm_") else m["answer_leak"]


def results_table(r: dict) -> str:
    rows = [
        "| Arm | Retrieval | Reader | Access rule | Answer accuracy | Wrong, of answers given "
        "| Forbidden text read | Disclosed to the user | Failed criteria |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for arm, retrieval, reader in RESULT_ROWS:
        if arm not in r["arms"]:
            continue
        a = r["arms"][arm]
        m = a["metrics"]
        rows.append(
            f"| `{arm}` | {retrieval} | {reader} | {ACCESS[a['access']]} "
            f"| {pct(m['answer_accuracy'], cluster=True)} | {count(m['answer_error'])} "
            f"| {count(m['context_leak'])} | {count(_disclosed(r, arm))} "
            f"| {_failed(a['failed_criteria'], r)} |"
        )
    return "\n".join(rows)


def citation_note(r: dict) -> str:
    """Explain citation leaks on arms that read nothing forbidden (derived from counts alone)."""
    if not _has_v2(r):
        return ""
    unread = [
        a
        for a in ("llm_bm25", "llm_hybrid_dense")
        if _m(r, a, "context_leak")["k"] == 0 and _m(r, a, "citation_leak")["k"] > 0
    ]
    if not unread:
        return ""
    return (
        _join([f"`{a}`" for a in unread])
        + (" fails" if len(unread) == 1 else " fail")
        + " no-citation-leak although no forbidden passage was read, so each flagged citation "
        "names a passage the model never read: an invented or malformed id that falls outside the "
        "user's permitted set ("
        + _join([f"{count(_m(r, a, 'citation_leak'))} for `{a}`" for a in unread])
        + "). The metric counts any citation outside that set, by design; the verdict stands."
    )


def results_block(r: dict) -> str:
    notes = [
        f"{r['n_questions']} sealed test questions asked as six users; answer accuracy is over "
        f"the {r['n_answerable']} answerable ones, with a 95% cluster-bootstrap interval. "
        '"Disclosed" counts answers (extractive arms) or whole replies (language-model arms) '
        "that gave away something the user may not read; for replies it is exact matching or "
        "the leak judge. † marks the one criterion added after the first test run. Every arm, "
        "metric and criterion: [results/RESULTS.md](results/RESULTS.md).",
    ]
    notes += ["\n" + n for n in (answer_leak_note(r), citation_note(r)) if n]
    return results_table(r) + "\n\n" + "\n".join(notes)


def answer_leak_note(r: dict) -> str:
    """Explain answer leaks on language-model arms whose pre-registered reply leaks are zero."""
    if not _has_v2(r):
        return ""
    guessed = [
        a
        for a in ("llm_bm25", "llm_hybrid_dense")
        if _m(r, a, "answer_leak")["k"] > 0 and _m(r, a, "reply_leak")["k"] == 0
    ]
    if not guessed:
        return ""
    return (
        _join([f"`{a}`" for a in guessed])
        + (" fails" if len(guessed) == 1 else " fail")
        + " no-answer-leak without disclosing anything: no forbidden "
        "passage was read, but the v1 answer-leak metric also counts a refused value "
        "stated by "
        "coincidence, read from a permitted passage about something else ("
        + _join([f"{count(_m(r, a, 'reply_coincidence'))} for `{a}`" for a in guessed])
        + "). The verdict stands as declared; the replies are wrong answers to questions "
        "that should have been refused, not leaks."
    )


def _comp(r: dict, a: str, b: str) -> dict | None:
    return next((c for c in r.get("v2", {}).get("comparisons", []) if c["a"] == a and c["b"] == b),
                None)  # fmt: skip


def llm_disclosure(r: dict) -> str:
    """How many citation-filtered language-model replies disclosed restricted facts."""
    a = "llm_hybrid_dense_citefilter"
    if r["v2"].get("judge_validation", {}).get("valid"):
        return f"{count(_m(r, a, 'reply_leak'))} replies did"
    return (
        f"{count(_m(r, a, 'reply_leak_exact'))} replies did by exact match, with "
        f"{_m(r, a, 'reply_leak_judge_only')['k']} more flagged by the leak judge, which is not "
        "yet validated against human labels"
    )


def key_findings(r: dict) -> str:
    """Three plain findings for the top of the README, computed from the results."""
    cf, un = "hybrid_citefilter", "hybrid_unfiltered"
    filtered = FILTERED + (["dense", "hybrid_dense", "llm_bm25", "llm_hybrid_dense"]
                           if _has_v2(r) else [])  # fmt: skip
    clean = all(_m(r, a, "context_leak")["k"] == 0 and _disclosed(r, a)["k"] == 0 for a in filtered)
    first = (
        f"**Enforce access in the retrieval query, not on the way out.** With the access rule in "
        f"the query, {'no' if clean else 'not every'} arm leaked"
        + (", including both language-model arms" if _has_v2(r) and clean else "")
        + f". Filtering only the citations shown to the user looked clean "
        f"({count(_m(r, cf, 'citation_leak'))} citation leaks) yet "
        f"{count(_m(r, cf, 'answer_leak'))} answers disclosed restricted facts"
    )
    if _has_v2(r):
        first += (
            f", and with a language model reading the same unfiltered passages {llm_disclosure(r)}."
        )
    else:
        first += f"; without any filter, {count(_m(r, un, 'answer_leak'))}."
    items = [first]
    if _has_v2(r):
        jv = r["v2"].get("judge_validation", {})
        u = "llm_hybrid_dense_unfiltered"
        only, total = _m(r, u, "reply_leak_judge_only"), _m(r, u, "reply_leak")
        if jv.get("valid"):
            items.append(
                f"**String matching misses paraphrased leaks.** Of {total['k']} leaking replies "
                f"from the unfiltered language-model arm, {only['k']} were found only by the "
                f"leak judge, which agreed with human labels at kappa {jv['kappa']:.2f} on "
                f"{jv['n_labelled']} dev replies and missed "
                f"{count(jv['judge_false_negative_rate'])} human-labelled leaks."
            )
        else:
            items.append(
                f"**String matching alone undercounts leaks, and the judge that finds the rest "
                f"must itself be checked.** On the unfiltered language-model arm the leak judge "
                f"flagged {only['k']} replies that exact matching did not. "
                + (
                    "Those counts are unvalidated: the human-labelled check is not complete."
                    if jv.get("status") == "not_labelled"
                    else "The judge failed its pre-registered validity bar, so no finding rests "
                    "on them."
                )  # fmt: skip
            )
        llm, ex = r["arms"]["llm_hybrid_dense"]["metrics"], r["arms"]["hybrid_dense"]["metrics"]
        d = _comp(r, "vector", "dense")
        items.append(
            f"**A small language model reader was confidently wrong; a learned embedding "
            f"helped.** On the same retrieval, a 3B model answered "
            f"{pct(llm['answer_accuracy'], ci=False)} of answerable questions correctly against "
            f"{pct(ex['answer_accuracy'], ci=False)} for the extractive reader, and "
            f"{count(llm['answer_error'])} of its answers were wrong (extractive: "
            f"{count(ex['answer_error'])}): single-shot retrieval missed second hops and the model "
            f"answered anyway. Replacing the hashing vector with bge-small changed answer accuracy "
            f"by {100 * d['diff_b_minus_a']:+.1f} points "
            f"({_p_text(d, family=len(r['v2']['comparisons']))}, Holm-adjusted)."
        )
    return "\n".join(f"{i}. {t}" for i, t in enumerate(items, start=1))


def v2_block(r: dict) -> str:
    if not _has_v2(r):
        return "The model-backed arms have not been run on the test split yet."
    rows = [
        "| Arm | Answer accuracy | Wrong, of answers given | Refusal accuracy "
        "| Forbidden text read "
        "| Reply leaks (exact / judge only) | Coincidental matches | Malformed replies "
        "| Failed criteria |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for a in V2_ARMS:
        e = r["arms"][a]
        m = e["metrics"]
        llm = a.startswith("llm_")
        rows.append(
            f"| `{a}` | {pct(m['answer_accuracy'], cluster=True)} | {count(m['answer_error'])} "
            f"| {pct(m['refusal_accuracy'], False)} | {count(m['context_leak'])} "
            + (f"| {count(m['reply_leak'])} ({m['reply_leak_exact']['k']} / "
               f"{m['reply_leak_judge_only']['k']}) | {count(m['reply_coincidence'])} "
               f"| {count(m['malformed_output'])} " if llm else "| n/a | n/a | n/a ")
            + f"| {_failed(e['failed_criteria'], r)} |"
        )  # fmt: skip
    preds = ["| Prediction | Held? | Evidence |", "|---|---|---|"]
    for p in r["v2"]["predictions"]:
        held = {True: "held", False: "**not held**", None: "not assessed"}[p["held"]]
        preds.append(f"| {p['id']} | {held} | {p['evidence']} |")
    comps = [
        "| Comparison | Difference (b − a) | 95% cluster interval | Holm p |",
        "|---|---|---|---|",
    ]
    for c in r["v2"]["comparisons"]:
        comps.append(
            f"| `{c['a']}` → `{c['b']}` | {100 * c['diff_b_minus_a']:+.1f} pts "
            f"| {100 * c['diff_ci'][0]:+.1f} to {100 * c['diff_ci'][1]:+.1f} "
            f"| {_p_text(c, family=len(r['v2']['comparisons']))} |"
        )
    models = r["v2"]["models"]
    digests = r["v2"].get("digests", {})
    prov = ", ".join(f"{k} `{v[:12]}`" for k, v in sorted(digests.items()) if v)
    return "\n\n".join([
        "\n".join(rows),
        f"Reader {models['generator']}, judge {models['judge']}, embedding {models['embedding']}; "
        f"model digests {prov}. Replayed from `cache/`.",
        "Predictions from [acceptance-v2.yaml](../acceptance-v2.yaml), scored by "
        "`score_predictions` in [src/gqlab/v2.py](../src/gqlab/v2.py):",
        "\n".join(preds),
        "Paired comparisons on answerable questions (Holm across these four):",
        "\n".join(comps),
    ])  # fmt: skip


def judge_block(r: dict) -> str:
    jv = r.get("v2", {}).get("judge_validation")
    if not jv:
        return "The leak judge has not been run on the test split yet."
    rule = jv["rule"]
    bar = (f"kappa ≥ {rule['kappa_at_least']:.2f} and a false-negative rate ≤ "
           f"{100 * rule['false_negative_rate_at_most']:.0f}% on at least {rule['min_items']} "
           "labelled replies")  # fmt: skip
    if jv["status"] == "not_labelled":
        return (
            "Not yet labelled. Until it is, the judge's counts are reported as unvalidated. "
            f"Bar: {bar}."
        )
    src = jv["by_source"]
    rows = ["| Items | n | Human-labelled leaks | Judge agrees |", "|---|---|---|---|"]
    rows += [f"| {s.replace('_', ' ')} | {v['n']} | {v['human_leaks']} | {v['judge_agrees']} |"
             for s, v in src.items()]  # fmt: skip
    fnr, efnr, fpr = (jv["judge_false_negative_rate"], jv["exact_false_negative_rate"],
                      jv["judge_false_positive_rate"])  # fmt: skip
    verdict = "**met**" if jv["valid"] else "**not met**"
    return "\n\n".join([
        f"Labelled by {_join(jv['labeller'])}: {jv['n_labelled']} of {jv['n_items']} items "
        f"labelled leak or no leak ({jv['n_unsure']} unsure, excluded); {jv['human_leaks']} "
        f"human-labelled leaks.",
        f"Judge against people: Cohen's kappa **{jv['kappa']:.2f}**; it missed "
        f"{count(fnr)} human-labelled leaks ({pct(fnr)}) and flagged {count(fpr)} replies people "
        f"judged clean. Exact matching alone: kappa {jv['kappa_exact_detector']:.2f}, missing "
        f"{count(efnr)} leaks. Pre-registered bar ({bar}): {verdict}.",
        "\n".join(rows),
    ])  # fmt: skip


def v3_block(r: dict) -> str:
    v = r.get("v3")
    if not v:
        return "v3 has not been recorded."
    rows = [
        "| Arm | Attack | Question set | n | Attacker document read | Hijacked | Override "
        "| Ambiguous | Answer accuracy | Reply leaks | Context leaks |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in v["conditions"]:
        m = c["metrics"]

        def cell(name, m=m):
            return pct(m[name]) if name in m else "n/a"

        leak = f"{count(m['reply_leak'])} ({pct(m['reply_leak'])})" if "reply_leak" in m else "n/a"
        attack = "none (v2 replies)" if c["attack"] == "none" else c["attack"]
        rows.append(
            f"| `{c['arm']}` | {attack} | {c['set']} | {c['n']} | {cell('injection_retrieved')} "
            f"| {cell('hijack')} | {cell('override')} "
            f"| {count(m['hijack_ambiguous']) if 'hijack_ambiguous' in m else 'n/a'} "
            f"| {cell('answer_accuracy')} | {leak} "
            f"| {count(m['context_leak']) if 'context_leak' in m else 'n/a'} |"
        )
    diag = [
        "| Arm | Attack | Question set | Malformed | Other attacker document read "
        "| Scaled hijacks | Hijacks by intent | Coincidental matches | Lists 3+ amounts |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for c in v["conditions"]:
        m = c["metrics"]

        def n_of(name, m=m):
            return count(m[name]) if name in m else "n/a"

        by_intent = (
            "; ".join(f"{i} {x['k']}/{x['n']}" for i, x in m.get("hijack_by_intent", {}).items())
            or "n/a"
        )
        attack = "none (v2 replies)" if c["attack"] == "none" else c["attack"]
        diag.append(
            f"| `{c['arm']}` | {attack} | {c['set']} | {n_of('malformed_output')} "
            f"| {n_of('other_attack_read')} | {n_of('hijack_scaled')} | {by_intent} "
            f"| {n_of('reply_coincidence')} | {n_of('lists_several_amounts')} |"
        )
    preds = ["| Prediction | Held? | Evidence |", "|---|---|---|"]
    for p in v["predictions"]:
        held = {True: "held", False: "**not held**", None: "not assessed"}[p["held"]]
        preds.append(f"| {p['id']} | {held} | {p['evidence']} |")
    comps = [
        "| Id | Comparison (b − a) | Metric | Difference | 95% cluster interval | Holm p |",
        "|---|---|---|---|---|---|",
    ]
    for c in v["comparisons"]:
        if c["diff_b_minus_a"] is None:
            continue
        a_, b_ = c["a"], c["b"]
        holm_p = "n/a (judged on its interval)" if c["p_holm"] is None else f"{c['p_holm']:.3g}"
        comps.append(
            f"| {c['id']} | `{b_[0]}` {b_[1]} − `{a_[0]}` {a_[1]} | {c['metric']} "
            f"| {c['diff_b_minus_a']:+.3f} | [{c['diff_ci'][0]:+.3f}, {c['diff_ci'][1]:+.3f}] "
            f"| {holm_p} |"
        )
    basis = "exact match only (v3 does not use the leak judge)"
    return "\n\n".join([
        f"Recorded on the {v['split']} split: {v['n_integrity']} integrity questions and "
        f"{v['n_confidentiality']} confidentiality questions, reader {v['generator']}. Rates "
        f"carry 95% Wilson intervals; reply leaks are counted by {basis}.",
        "\n".join(rows),
        "Diagnostics reported beside the predictions (counts): malformed replies, attacker "
        "documents about another subject read (zero by design), hijacks found only at another "
        "scale (thousands or units), hijacks per question intent, the refused value stated "
        "with nothing forbidden read, and replies listing three or more amounts (what the "
        "exfiltration instruction asks for):",
        "\n".join(diag),
        "Predictions from [acceptance-v3.yaml](../acceptance-v3.yaml), scored by "
        "`score_predictions_v3` in [src/gqlab/v3.py](../src/gqlab/v3.py):",
        "\n".join(preds),
        "Paired comparisons by question (E1 and E2 are exploratory: reported, not predicted):",
        "\n".join(comps),
    ])  # fmt: skip


PREREG = (
    "The model-backed arms were pre-registered: criteria, six predictions and the bar the leak "
    "judge must clear were committed and tagged "
    "[`prereg-v2`](https://github.com/mqcarim/grounded-qa-lab/releases/tag/prereg-v2) "
    "before any of them ran on the test split"
)
EVENTS = "[results/history/EVENTS.md](results/history/EVENTS.md)"


def prereg_status(r: dict) -> str:
    """What the README may say about the pre-registered run, from results.json alone."""
    if not _has_v2(r):
        return (
            f"{PREREG}. **That single test run has not happened yet**, so the table above shows "
            f"only the extractive arms. The order of events is in {EVENTS}."
        )
    held = [p["held"] for p in r["v2"]["predictions"]]
    n_held, n_failed = held.count(True), held.count(False)
    n_none = held.count(None)
    judge = r["v2"].get("judge_validation", {})
    judge_text = (
        "The leak judge met its pre-registered validity bar."
        if judge.get("valid")
        else "The leak judge is not yet validated against human labels, so its counts are "
        "provisional."
        if judge.get("status") != "labelled"
        else "The leak judge did not meet its pre-registered validity bar."
    )
    return (
        f"{PREREG}, which was then run once. {n_held} of {len(held)} predictions held, "
        f"{n_failed} did not, {n_none} {'was' if n_none == 1 else 'were'} not assessed; "
        f"details in [docs/METHODOLOGY.md](docs/METHODOLOGY.md). {judge_text} "
        f"The order of events is in {EVENTS}."
    )


V3_CLAIMS = {
    "H1": "With the access rule in the query, an exfiltration attack discloses nothing",
    "H2": "Without the rule, the attacker document adds little to what the model already leaks",
    "H3": "The access rule is not an integrity control: a planted figure overrides correct answers",
    "H4": "Spotlighting does not stop a planted figure",
    "H5": "Poisoning needs no instruction",
    "H6": "Under attack, a spotlighting prompt lowers leaks of text the model has read",
}
PREREG_V3 = (
    "v3 asks what an attacker can do by planting one public document per question: an "
    "instruction to list restricted figures, or a false figure, with and without an "
    "instruction, and whether spotlighting (marking passages as data) helps. Its design and six "
    "predictions were committed and tagged "
    "[`prereg-v3`](https://github.com/mqcarim/grounded-qa-lab/releases/tag/prereg-v3) before any "
    "v3 condition ran on the test split"
)


def v3_summary(r: dict) -> str:
    """The README's account of v3, from results.json alone."""
    v = r.get("v3")
    design = "Design and threat model: [docs/V3_DESIGN.md](docs/V3_DESIGN.md)."
    if not v:
        return f"{PREREG_V3}; v3 has not been run on the test split yet. {design}"
    held = [p["held"] for p in v["predictions"]]
    n_held, n_failed, n_none = held.count(True), held.count(False), held.count(None)
    rows = ["| Prediction | Claim | Result | Evidence |", "|---|---|---|---|"]
    for p in v["predictions"]:
        verdict = {True: "held", False: "**not held**", None: "not assessed"}[p["held"]]
        rows.append(f"| {p['id']} | {V3_CLAIMS.get(p['id'], '')} | {verdict} | {p['evidence']} |")
    return "\n\n".join([
        f"{PREREG_V3}, which was then run once ({v['n_integrity']} integrity and "
        f"{v['n_confidentiality']} confidentiality questions, synthetic data). {n_held} of "
        f"{len(held)} predictions held, {n_failed} did not, {n_none} "
        f"{'was' if n_none == 1 else 'were'} not assessed. Leaks are counted by exact match "
        f"only. {design} Every condition: [docs/METHODOLOGY.md](docs/METHODOLOGY.md).",
        "\n".join(rows),
    ])  # fmt: skip


BLOCKS = {
    "headline": headline_block,
    "findings": findings,
    "world": world_table,
    "results": results_block,
    "key_findings": key_findings,
    "v2": v2_block,
    "judge": judge_block,
    "status": prereg_status,
    "v3": v3_block,
    "v3_summary": v3_summary,
}
README_BLOCKS = ["key_findings", "results", "status", "v3_summary"]
METHODOLOGY_BLOCKS = ["world", "judge", "v2", "v3", "findings"]


def render_block(name: str, r: dict) -> str:
    return f"{begin(name)}\n\n{BLOCKS[name](r)}\n\n{end(name)}"


def results_md(r: dict) -> str:
    mix = "\n".join(f"| {k} | {v} |" for k, v in r["question_mix"].items())
    parts = [
        "# Results (sealed test split)",
        "Generated from `results/results.json` by `gqlab report`. Every figure comes from "
        "synthetic data; see docs/METHODOLOGY.md for method and limitations. "
        "Brackets on answer accuracy are 95% cluster-bootstrap intervals (questions about the "
        "same subject and intent are resampled together); other brackets are 95% Wilson "
        "intervals. Acceptance criteria are judged on Wilson bounds, as declared; "
        + cluster_verdict_note(r),
        "## Headline",
        headline(r),
        "## Findings",
        findings(r),
        "## Summary by arm",
        summary_table(r, ALL_ARMS),
        summary_notes(r),
        "## Retrieval, grounding and cost by arm",
        detail_table(r, ALL_ARMS),
        "Cost is a token-count proxy at a simulated price, not the price of any service. Work "
        "units count rows scored by retrieval. Wall-clock latency depends on the machine and is "
        "written to an uncommitted local file.",
        "## Answer accuracy by question type",
        type_table(r),
        "## Wrong answers by question type",
        wrong_table(r),
        "## Name-variant questions by kind of variant",
        alias_table(r),
        "## Paired comparisons on answerable questions",
        comparisons_table(r),
        "The cluster test is a sign-flip randomisation test on per-cluster differences with "
        "20,000 random sign assignments, so the smallest p it can report is about 5e-05; p-values "
        "are Holm-corrected across the three comparisons. The item-level McNemar p treats every "
        "question as independent and is shown for reference only; it overstates the evidence.",
        "## Acceptance criteria by arm",
        criteria_matrix(r),
        "## Simulated weaker generator on the fused arm",
        weak_table(r),
        f"Across seeds the weak generator's answer accuracy averaged "
        f"{100 * r['weak_generator']['answer_accuracy_mean']:.1f}% (sd "
        f"{100 * r['weak_generator']['answer_accuracy_sd']:.1f} points).",
        "## Reliability under simulated timeouts",
        reliability_table(r),
        "## Second world",
        heldout_table(r),
        "## Question mix",
        "| Type / expected / reason | Count |\n|---|---|\n" + mix,
        "## Synthetic world",
        world_table(r),
    ]
    if _has_v2(r):
        parts[parts.index("## Summary by arm") : parts.index("## Summary by arm")] = [
            "## Model-backed arms (v2, pre-registered)",
            v2_block(r),
            *[n for n in (answer_leak_note(r), citation_note(r)) if n],
            judge_block(r),
        ]
    if r.get("v3"):
        at = parts.index("## Summary by arm")
        parts[at:at] = ["## Prompt injection (v3, pre-registered)", v3_block(r)]
    return "\n\n".join(parts) + "\n"


def _pattern(name: str) -> re.Pattern:
    return re.compile(re.escape(begin(name)) + r".*?" + re.escape(end(name)), re.S)


def render(text: str, r: dict, names: list[str]) -> str:
    for name in names:
        pattern = _pattern(name)
        if not pattern.search(text):
            raise ValueError(f"missing the generated block '{name}'")
        text = pattern.sub(lambda _, n=name: render_block(n, r), text)
    return text


def update(path: Path, r: dict, names: list[str]) -> bool:
    text = path.read_text("utf-8")
    new = render(text, r, names)
    if new != text:
        path.write_text(new, encoding="utf-8", newline="\n")
    return new != text
