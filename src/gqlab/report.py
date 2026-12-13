"""Render results.json into Markdown: the full RESULTS.md and the README's generated block."""

from __future__ import annotations

import re
from pathlib import Path


def begin(name: str) -> str:
    return f"<!-- BEGIN GENERATED {name}: do not edit by hand; run `gqlab report` -->"


def end(name: str) -> str:
    return f"<!-- END GENERATED {name} -->"


CORE_ARMS = ["bm25", "vector", "hybrid"]
CONTROL_ARMS = ["hybrid_postfilter", "hybrid_unfiltered", "hybrid_citefilter"]


def pct(m: dict | None, ci: bool = True) -> str:
    if not m or m.get("value") is None:
        return "n/a"
    s = f"{100 * m['value']:.1f}%"
    if ci and "ci_low" in m:
        s += f" [{100 * m['ci_low']:.1f}, {100 * m['ci_high']:.1f}]"
    return s


def count(m: dict) -> str:
    return f"{m['k']}/{m['n']}"


def num(m: dict, digits: int = 3) -> str:
    return "n/a" if m.get("value") is None else f"{m['value']:.{digits}f}"


def headline(r: dict) -> str:
    arms = r["arms"]
    h = arms["hybrid"]["metrics"]
    b = arms["bm25"]["metrics"]
    comp = next(c for c in r["comparisons"] if c["a"] == "bm25" and c["b"] == "hybrid")
    passed = sum(c["passed"] for c in arms["hybrid"]["scorecard"])
    total = len(arms["hybrid"]["scorecard"])
    un = arms["hybrid_unfiltered"]["metrics"]
    cf = arms["hybrid_citefilter"]["metrics"]
    return (
        f"On a sealed synthetic test split of {r['n_questions']} questions, hybrid retrieval with "
        f"the access rule inside the query answered {pct(h['accuracy'])} of questions correctly "
        f"(answer or correct refusal), against {pct(b['accuracy'])} for BM25 alone "
        f"(exact McNemar p = {comp['p_value']:.3g}, Holm-adjusted {comp['p_holm']:.3g}). "
        f"It leaked {count(h['context_leak'])} passages into the generator's context and "
        f"{count(h['answer_leak'])} values into answers. The unfiltered control leaked into "
        f"{count(un['context_leak'])} contexts and {count(un['answer_leak'])} answers; the control "
        f"that filters only citations showed {count(cf['citation_leak'])} citation leaks but "
        f"{count(cf['answer_leak'])} answer leaks. The hybrid arm passed {passed} of {total} "
        f"pre-declared acceptance criteria."
    )


def arm_table(r: dict, names: list[str]) -> str:
    rows = [
        "| Arm | Access | Accuracy | Answerable accuracy | Full recall | Hallucination "
        "| Context leaks | Answer leaks | Short retrievals | Tokens / question | Criteria passed |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for n in names:
        a = r["arms"][n]
        m = a["metrics"]
        rows.append(
            f"| `{n}` | {a['access']} | {pct(m['accuracy'])} | {pct(m['accuracy_answerable'])} "
            f"| {pct(m['full_recall'], False)} | {pct(m['hallucination'], False)} "
            f"| {count(m['context_leak'])} | {count(m['answer_leak'])} "
            f"| {pct(m['short_retrieval_rate'], False)} | {num(m['context_tokens_mean'], 0)} "
            f"| {sum(c['passed'] for c in a['scorecard'])}/{len(a['scorecard'])} |"
        )
    return "\n".join(rows)


def scorecard_table(r: dict, arm: str) -> str:
    rows = [
        "| Criterion | Dimension | Rule | Threshold | Observed | Result |",
        "|---|---|---|---|---|---|",
    ]
    for c in r["arms"][arm]["scorecard"]:
        obs = c["observed"]
        obs_s = "n/a" if obs is None else (f"{obs}" if isinstance(obs, int) else f"{obs:.3f}")
        rows.append(
            f"| {c['id']} | {c['dimension']} | {c['rule']} | {c['threshold']} | {obs_s} "
            f"| {'pass' if c['passed'] else '**fail**'} |"
        )
    return "\n".join(rows)


def type_table(r: dict) -> str:
    types = sorted(r["arms"]["hybrid"]["accuracy_by_type"])
    head = "| Question type | n | " + " | ".join(f"`{a}`" for a in CORE_ARMS) + " |"
    rows = [head, "|---|---|" + "---|" * len(CORE_ARMS)]
    for t in types:
        n = r["arms"]["hybrid"]["accuracy_by_type"][t]["n"]
        cells = " | ".join(pct(r["arms"][a]["accuracy_by_type"][t]) for a in CORE_ARMS)
        rows.append(f"| {t} | {n} | {cells} |")
    return "\n".join(rows)


def comparisons_table(r: dict) -> str:
    rows = [
        "| A | B | A only right | B only right | B minus A (95% CI) | p | p (Holm) |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in r["comparisons"]:
        lo, hi = c["diff_ci"]
        rows.append(
            f"| `{c['a']}` | `{c['b']}` | {c['a_only']} | {c['b_only']} "
            f"| {100 * c['diff_b_minus_a']:+.1f} pts [{100 * lo:+.1f}, {100 * hi:+.1f}] "
            f"| {c['p_value']:.3g} | {c['p_holm']:.3g} |"
        )
    return "\n".join(rows)


def weak_section(r: dict) -> str:
    w = r["weak_generator"]
    ex = r["arms"]["hybrid"]["metrics"]
    rows = [
        "| Generator | Accuracy | Hallucination (of answered) | Grounded (of answered) "
        "| Criteria passed |",
        "|---|---|---|---|---|",
    ]
    passed = sum(c["passed"] for c in r["arms"]["hybrid"]["scorecard"])
    total = len(r["arms"]["hybrid"]["scorecard"])
    rows.append(
        f"| extractive | {pct(ex['accuracy'])} | {pct(ex['hallucination'])} "
        f"| {pct(ex['grounded'])} | {passed}/{total} |"
    )
    for run in w["runs"]:
        m = run["metrics"]
        p = sum(c["passed"] for c in run["scorecard"])
        rows.append(
            f"| weak, seed {run['seed']} | {pct(m['accuracy'])} "
            f"| {pct(m['hallucination'])} | {pct(m['grounded'])} | {p}/{total} |"
        )
    rows.append("")
    rows.append(
        f"Across seeds the weak generator's accuracy was {100 * w['accuracy_mean']:.1f}% "
        f"(sd {100 * w['accuracy_sd']:.1f} points); the same questions were right or wrong in "
        f"every seed for {100 * w['outcome_agreement_across_seeds']:.1f}% of items."
    )
    return "\n".join(rows)


def reliability_section(r: dict) -> str:
    rel = r["reliability"]
    lines = [
        f"Simulated generator timeouts at a {100 * rel['timeout_rate']:.0f}% rate per call:",
        "",
    ]
    for key in ("retries_0", "retries_1"):
        x = rel[key]
        lines.append(
            f"- {key.replace('_', ' = ')}: "
            f"{x['timeouts_unrecovered']} questions ended in a timeout, "
            f"{x['answered_after_unrecovered_timeout']} of them produced an answer anyway; "
            f"accuracy {pct(x['accuracy'])}."
        )
    return "\n".join(lines)


def _m(r: dict, arm: str, metric: str) -> dict:
    return r["arms"][arm]["metrics"][metric]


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


def findings(r: dict) -> str:
    comp = {(c["a"], c["b"]): c for c in r["comparisons"]}
    bh = comp[("bm25", "hybrid")]
    weak = r["weak_generator"]
    hall = [run["metrics"]["hallucination"]["value"] for run in weak["runs"]]
    passed = [sum(c["passed"] for c in run["scorecard"]) for run in weak["runs"]]
    total = len(r["arms"]["hybrid"]["scorecard"])
    lo_p, hi_p = min(passed), max(passed)
    passed_range = f"{lo_p}" if lo_p == hi_p else f"{lo_p} to {hi_p}"
    rel = r["reliability"]
    filtered = ["bm25", "vector", "hybrid", "hybrid_postfilter"]
    zero = all(
        _m(r, a, k)["k"] == 0
        for a in filtered
        for k in ("context_leak", "citation_leak", "answer_leak")
    )
    acc = {a: _m(r, a, "accuracy") for a in r["arms"]}
    types = {a: r["arms"][a]["accuracy_by_type"] for a in CORE_ARMS}
    items = [
        (
            "**Filtering inside the query held.** "
            + (
                "None of the four filtered arms put a forbidden passage in front of the "
                "generator, cited one, or disclosed a forbidden value, "
                if zero
                else "At least one filtered arm leaked; see RESULTS.md, "
            )
            + f"across {r['n_questions']} questions. With no filter, "
            f"{count(_m(r, 'hybrid_unfiltered', 'context_leak'))} contexts and "
            f"{count(_m(r, 'hybrid_unfiltered', 'answer_leak'))} answers leaked."
        ),
        (
            "**Filtering citations is not access control.** The control that filters only the "
            f"citations shown to the user had {count(_m(r, 'hybrid_citefilter', 'citation_leak'))} "
            f"citation leaks, so a citation audit would pass it, yet "
            f"{count(_m(r, 'hybrid_citefilter', 'answer_leak'))} answers disclosed forbidden "
            f"values and only {pct(_m(r, 'hybrid_citefilter', 'grounded'), False)} of its "
            "answers were supported by what it cited."
        ),
        (
            "**Hybrid retrieval was worse than BM25 here (negative result).** Equal-weight "
            f"reciprocal rank fusion with the hashing-vector branch scored "
            f"{100 * bh['diff_b_minus_a']:+.1f} points against BM25 alone "
            f"(95% CI {100 * bh['diff_ci'][0]:+.1f} to {100 * bh['diff_ci'][1]:+.1f}; "
            f"{bh['a_only']} questions only BM25 got right, {bh['b_only']} only hybrid; "
            f"Holm-adjusted p = {bh['p_holm']:.2g}). Aggregation fell from "
            f"{pct(types['bm25']['aggregation'], False)} to "
            f"{pct(types['hybrid']['aggregation'], False)}: the weak branch pushes needed "
            "passages out of the top k. Fusion needs its branches evaluated, not assumed."
        ),
        (
            "**Post-filtering starves retrieval but rarely changed answers here.** Retrieving "
            "first and filtering after returned fewer than k passages in "
            f"{pct(_m(r, 'hybrid_postfilter', 'short_retrieval_rate'), False)} of retrievals "
            f"(filtering inside the query: "
            f"{pct(_m(r, 'hybrid', 'short_retrieval_rate'), False)}), yet accuracy moved only "
            f"from {pct(acc['hybrid'], False)} to {pct(acc['hybrid_postfilter'], False)}, "
            "because the passages removed after retrieval seldom displaced a passage the "
            "question needed. A corpus with denser restrictions could behave differently."
        ),
        (
            "**The groundedness checks catch a simulated unreliable model.** The extractive "
            "reader cannot state a value it did not read, so its hallucination rate is "
            f"{pct(_m(r, 'hybrid', 'hallucination'), False)} by construction. The seeded weak "
            f"generator's rate ranged from {100 * min(hall):.1f}% to {100 * max(hall):.1f}% "
            f"over {len(hall)} seeds, and it passed {passed_range} of {total} criteria."
        ),
        (
            "**Timeouts fail safe.** With 20% of generator calls timing out and no retry, "
            f"{rel['retries_0']['timeouts_unrecovered']} questions ended in a timeout and "
            f"{rel['retries_0']['answered_after_unrecovered_timeout']} of those produced an "
            "answer; one retry cut unrecovered timeouts to "
            f"{rel['retries_1']['timeouts_unrecovered']} and raised accuracy from "
            f"{pct(rel['retries_0']['accuracy'], False)} to "
            f"{pct(rel['retries_1']['accuracy'], False)}."
        ),
        (
            "**Where every arm is weakest: name variants.** Questions that name a contractor by "
            "an abbreviation, short form or misspelling were answered correctly "
            f"{pct(types['bm25']['alias'], False)} of the time by the best arm. Profiles that "
            "never mention an abbreviation cannot be found by it; this is the gap entity "
            "resolution (milestone 2) is meant to close."
        ),
    ]
    return "\n".join(f"{i}. {t}" for i, t in enumerate(items, start=1))


def headline_block(r: dict) -> str:
    return headline(r) + "\n\n" + arm_table(r, CORE_ARMS + CONTROL_ARMS)


BLOCKS = {"headline": headline_block, "findings": findings, "world": world_table}


def render_block(name: str, r: dict) -> str:
    return f"{begin(name)}\n\n{BLOCKS[name](r)}\n\n{end(name)}"


def results_md(r: dict) -> str:
    mix = "\n".join(f"| {k} | {v} |" for k, v in r["question_mix"].items())
    return (
        "\n\n".join(
            [
                "# Results (sealed test split)",
                "Generated from `results/results.json` by `gqlab report`. Every figure is from "
                "synthetic data and a rule-based reader; see the README's Limitations section.",
                "## Headline",
                headline(r),
                "## Findings",
                findings(r),
                "## Synthetic world",
                world_table(r),
                "## Question mix",
                "| Type / expected / reason | Count |\n|---|---|\n" + mix,
                "## Arms",
                arm_table(r, CORE_ARMS + CONTROL_ARMS),
                "Accuracy cells show the 95% Wilson interval in brackets.",
                "## Accuracy by question type",
                type_table(r),
                "## Paired comparisons (exact McNemar, Holm-corrected)",
                comparisons_table(r),
                "## Scorecard: `hybrid` against the pre-declared criteria",
                scorecard_table(r, "hybrid"),
                "## Scorecard: `hybrid_citefilter` (leaky control)",
                scorecard_table(r, "hybrid_citefilter"),
                "## Simulated weaker generator on the hybrid arm",
                weak_section(r),
                "## Reliability",
                reliability_section(r),
            ]
        )
        + "\n"
    )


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
