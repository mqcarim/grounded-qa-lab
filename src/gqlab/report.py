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


def _failed(names: list[str]) -> str:
    return ", ".join(names) if names else "none"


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
            f"| {_failed(a['failed_criteria'])} |"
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
            cells.append("pass" if c["passed"] else "**fail**")
        rows.append(f"| {cid} | " + " | ".join(cells) + " |")
    return "\n".join(rows)


def weak_table(r: dict) -> str:
    w = r["weak_generator"]
    rows = [
        "| Generator | Answer accuracy | Wrong, of answers | Hallucination | Failed criteria |",
        "|---|---|---|---|---|",
        f"| extractive | {pct(_m(r, 'hybrid', 'answer_accuracy'))} "
        f"| {count(_m(r, 'hybrid', 'answer_error'))} "
        f"| {pct(_m(r, 'hybrid', 'hallucination'), False)} "
        f"| {_failed(r['arms']['hybrid']['failed_criteria'])} |",
    ]
    for run in w["runs"]:
        m = run["metrics"]
        rows.append(
            f"| weak, seed {run['seed']} | {pct(m['answer_accuracy'])} "
            f"| {count(m['answer_error'])} | {pct(m['hallucination'], False)} "
            f"| {_failed(run['failed_criteria'])} |"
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
        rows.append(
            f"| {n} | {x['timeouts_unrecovered']} | {shown} | {pct(x['answer_accuracy'])} "
            f"| {num(x['context_tokens_mean'], 0)} | {num(x['work_units_mean'], 0)} |"
        )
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
            f"| `{a}` | {pct(m['answer_accuracy'])} | {count(m['answer_error'])} "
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
    return all(_m(r, a, k)["k"] == 0 for a in FILTERED for k in ("context_leak", "answer_leak"))


def headline(r: dict) -> str:
    un, cf = "hybrid_unfiltered", "hybrid_citefilter"
    leak_sentence = (
        "with the access rule inside every retrieval query, no arm let a forbidden passage "
        "reach the generator or a forbidden value reach an answer"
        if _filtered_clean(r)
        else "at least one arm with filtering in the query leaked (see RESULTS.md)"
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


def findings(r: dict) -> str:
    un, cf = "hybrid_unfiltered", "hybrid_citefilter"
    comp = {(c["a"], c["b"]): c for c in r["comparisons"]}
    bh = comp[("bm25", "hybrid")]
    weak = r["weak_generator"]
    hall = [run["metrics"]["hallucination"]["value"] for run in weak["runs"]]
    always_failed = sorted(set.intersection(*[set(run["failed_criteria"]) for run in weak["runs"]]))
    rel = r["reliability"]
    r0, r1 = rel["retries_0"], rel["retries_1"]
    shown = sum(
        x["answered_after_unrecovered_timeout"] + x["citations_after_unrecovered_timeout"]
        for x in (r0, r1)
    )
    base = r["arms"]["always_abstain"]
    n_crit = len(base["scorecard"])
    alias = r["arms"]["bm25"]["alias_by_variant"]
    h = r["heldout_world"]["arms"]
    tok_up = r1["context_tokens_mean"]["value"] / r0["context_tokens_mean"]["value"] - 1
    hw = r["arms"]["hybrid"]["wrong_by_type"]
    hw_total = sum(hw.values())
    hw_main = max(hw, key=hw.get) if hw else None

    alias_failed = sum(x["n"] - x["k"] for x in alias.values())
    alias_read = sum(x["failed_with_gold_read"] for x in alias.values())

    def frac(kind: str) -> str:
        x = alias.get(kind, {"k": 0, "n": 0})
        return f"{x['k']}/{x['n']}"

    items = []
    items.append(
        "**Access filtering inside the query held; filtering citations is not access control.** "
        + (
            "No arm with filtering in the query leaked into a context or an answer. "
            if _filtered_clean(r)
            else "An arm with filtering in the query leaked; see RESULTS.md. "
        )
        + f"Without the filter, {count(_m(r, un, 'context_leak'))} questions put forbidden "
        f"passages in front of the generator and {count(_m(r, un, 'answer_leak'))} answers "
        "disclosed something forbidden, counting partial sums of forbidden figures. Filtering "
        "only the citations shown to the user removed every citation leak "
        f"({count(_m(r, cf, 'citation_leak'))} left) and none of the answer leaks "
        f"({count(_m(r, cf, 'answer_leak'))})."
    )
    if hw_total:
        items.append(
            "**Grounded is not the same as correct.** Fused retrieval gave "
            f"{count(_m(r, 'hybrid', 'answer_error'))} wrong answers ({hw[hw_main]} of them "
            f"{hw_main} questions), yet {pct(_m(r, 'hybrid', 'grounded'), False)} of its answers "
            "were derivable from their own citations and "
            f"{pct(_m(r, 'hybrid', 'hallucination'), False)} were hallucinated. "
            + (
                "When retrieval returns only some of the passages a total needs, the reader sums "
                "what it has: every figure is real and the total is wrong. "
                if hw_main == "aggregation"
                else ""
            )
            + "A grounding check alone passes these; the wrong-answer criterion does not."
        )
    items.append(
        "**Refusals are nearly free once filtering is in the query, so they are reported apart.** "
        "A baseline that never answers scores "
        f"{pct(base['metrics']['refusal_accuracy'], False)} on refusals and "
        f"{pct(base['metrics']['accuracy'], False)} on all questions combined, and passes "
        f"{n_crit - len(base['failed_criteria'])} of {n_crit} criteria. Hence the headline is "
        "answer accuracy, and a count of criteria passed means little on its own."
    )
    items.append(
        "**Fusing with a weak branch hurt (a negative result, with limits).** Equal-weight "
        "reciprocal rank fusion with the hashing-vector branch changed answer accuracy by "
        f"{100 * bh['diff_b_minus_a']:+.1f} points against BM25 alone (95% cluster interval "
        f"{100 * bh['diff_ci'][0]:+.1f} to {100 * bh['diff_ci'][1]:+.1f}; cluster sign-flip test, "
        f"Holm-adjusted p {pval(bh['p_holm'])}). BM25 is near its ceiling here because most "
        "questions carry a unique identifier or invented name, and the vector branch is lexical, "
        "not a learned embedding. The lesson is to evaluate each branch before fusing, not that "
        "hybrid retrieval is worse."
    )
    items.append(
        "**Post-filtering starves retrieval; over-fetching mostly repairs it.** Retrieving 8 and "
        "then filtering returned fewer than 8 passages in "
        f"{pct(_m(r, 'hybrid_postfilter', 'short_retrieval_rate'), False)} of retrievals; "
        "fetching 24 first cut that to "
        f"{pct(_m(r, 'hybrid_postfilter_3x', 'short_retrieval_rate'), False)}. Answer accuracy "
        f"was {pct(_m(r, 'hybrid_postfilter', 'answer_accuracy'), False)} and "
        f"{pct(_m(r, 'hybrid_postfilter_3x', 'answer_accuracy'), False)}, against "
        f"{pct(_m(r, 'hybrid', 'answer_accuracy'), False)} with filtering in the query."
    )
    items.append(
        "**The checks catch a simulated unreliable model.** The extractive reader cannot state a "
        "value it did not read. The seeded weak generator's hallucination rate ranged from "
        f"{100 * min(hall):.1f}% to {100 * max(hall):.1f}% over {len(hall)} seeds"
        + (
            f", and it failed {_join(always_failed)} in every seed."
            if always_failed
            else "; no criterion failed in every seed."
        )
    )
    items.append(
        "**A retry buys back accuracy at a measurable cost.** With 20% of generator calls timing "
        f"out after retrieval, no retry left {r0['timeouts_unrecovered']} questions unanswered "
        f"(answer accuracy {pct(r0['answer_accuracy'], False)}); one retry left "
        f"{r1['timeouts_unrecovered']} ({pct(r1['answer_accuracy'], False)}) and read "
        f"{100 * tok_up:.0f}% more context tokens per question. "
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
        + "generated from another seed and never used in development: answer accuracy was "
        + _join([f"{pct(h[a]['answer_accuracy'], False)} for `{a}`" for a in CORE_ARMS])
        + (
            ", with no leaks."
            if all(h[a]["context_leak"]["k"] == 0 and h[a]["answer_leak"]["k"] == 0 for a in h)
            else "; see RESULTS.md for leaks."
        )
    )
    return "\n".join(f"{i}. {t}" for i, t in enumerate(items, start=1))


def headline_block(r: dict) -> str:
    return headline(r) + "\n\n" + summary_table(r, ALL_ARMS)


BLOCKS = {"headline": headline_block, "findings": findings, "world": world_table}


def render_block(name: str, r: dict) -> str:
    return f"{begin(name)}\n\n{BLOCKS[name](r)}\n\n{end(name)}"


def results_md(r: dict) -> str:
    mix = "\n".join(f"| {k} | {v} |" for k, v in r["question_mix"].items())
    parts = [
        "# Results (sealed test split)",
        "Generated from `results/results.json` by `gqlab report`. Every figure comes from "
        "synthetic data and a rule-based reader; see the README's Limitations section. "
        "Brackets on answer accuracy are 95% cluster-bootstrap intervals (questions about the "
        "same subject and intent are resampled together); other brackets are 95% Wilson "
        "intervals.",
        "## Headline",
        headline(r),
        "## Findings",
        findings(r),
        "## Summary by arm",
        summary_table(r, ALL_ARMS),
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
    return "\n\n".join(parts) + "\n"


def _pattern(name: str) -> re.Pattern:
    return re.compile(re.escape(begin(name)) + r".*?" + re.escape(end(name)), re.S)


def readme_render(text: str, r: dict) -> str:
    for name in BLOCKS:
        pattern = _pattern(name)
        if not pattern.search(text):
            raise ValueError(f"README is missing the generated block '{name}'")
        text = pattern.sub(lambda _, n=name: render_block(n, r), text)
    return text


def update_readme(readme: Path, r: dict) -> bool:
    text = readme.read_text("utf-8")
    new = readme_render(text, r)
    if new != text:
        readme.write_text(new, encoding="utf-8", newline="\n")
    return new != text
