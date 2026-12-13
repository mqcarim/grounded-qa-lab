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


def _p_text(c: dict, key: str = "p_holm") -> str:
    """Report a p-value at the test's resolution floor as a bound, not as an exact value."""
    floor = c.get("p_floor", 0.0) * (3 if key == "p_holm" else 1)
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
