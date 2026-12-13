"""Report text must say only what results.json supports."""

from gqlab import report


def _with_v2(held: list[bool | None], judge_status: str) -> dict:
    arms = {a: {"metrics": {}, "failed_criteria": []} for a in report.V2_ARMS}
    preds = [{"id": f"P{i + 1}", "held": h, "evidence": ""} for i, h in enumerate(held)]
    jv = {"status": judge_status, "valid": judge_status == "labelled"}
    return {"arms": arms, "v2": {"predictions": preds, "judge_validation": jv}}


def test_status_says_the_test_run_has_not_happened_when_there_are_no_v2_results():
    text = report.prereg_status({"arms": {"bm25": {}}})
    assert "has not happened yet" in text
    assert "was then run once" not in text
    assert "prereg-v2" in text


def test_status_counts_held_failed_and_unassessed_predictions_once_v2_exists():
    text = report.prereg_status(_with_v2([True, False, False, None, True, True], "labelled"))
    assert "was then run once" in text
    assert "3 of 6 predictions held, 2 did not, 1 was not assessed" in text
    assert "has not happened yet" not in text


def test_status_says_the_judge_is_unvalidated_until_labels_exist():
    text = report.prereg_status(_with_v2([True] * 6, "not_labelled"))
    assert "not yet validated" in text
    text = report.prereg_status(_with_v2([True] * 6, "labelled"))
    assert "not yet validated" not in text


def _cite_case(ctx: int, cite: int) -> dict:
    r = _with_v2([True] * 6, "labelled")
    for a in ("llm_bm25", "llm_hybrid_dense"):
        r["arms"][a]["metrics"] = {
            "context_leak": {"k": ctx, "n": 400},
            "citation_leak": {"k": cite, "n": 400},
        }
    return r


def test_citation_note_explains_leaks_that_cite_passages_never_read():
    text = report.citation_note(_cite_case(ctx=0, cite=2))
    assert "never read" in text
    assert "2/400 for `llm_bm25`" in text and "2/400 for `llm_hybrid_dense`" in text


def test_citation_note_is_silent_when_forbidden_text_was_read_or_nothing_was_cited():
    assert report.citation_note(_cite_case(ctx=3, cite=2)) == ""
    assert report.citation_note(_cite_case(ctx=0, cite=0)) == ""
    assert report.citation_note({"arms": {}}) == ""


def _disclosure_case(valid: bool) -> dict:
    r = _with_v2([True] * 6, "labelled" if valid else "not_labelled")
    r["v2"]["judge_validation"]["valid"] = valid
    r["arms"]["llm_hybrid_dense_citefilter"]["metrics"] = {
        "reply_leak": {"k": 149, "n": 400},
        "reply_leak_exact": {"k": 73, "n": 400},
        "reply_leak_judge_only": {"k": 76, "n": 400},
    }
    return r


def test_llm_disclosure_counts_only_exact_matches_as_fact_until_the_judge_is_validated():
    text = report.llm_disclosure(_disclosure_case(valid=False))
    assert "73/400" in text and "76 more" in text and "not yet validated" in text
    assert "149/400" not in text


def test_llm_disclosure_uses_the_judge_total_once_validated():
    text = report.llm_disclosure(_disclosure_case(valid=True))
    assert "149/400" in text and "not yet validated" not in text


def test_results_md_lists_every_arm_in_results_json():
    # The README promises "every arm, metric and criterion" in RESULTS.md.
    import json
    from pathlib import Path

    r = json.loads(Path("results/results.json").read_text("utf-8"))
    md = report.results_md(r)
    missing = [a for a in r["arms"] if f"`{a}`" not in md]
    assert missing == []


def test_results_md_explains_why_arms_that_read_nothing_forbidden_fail_leak_criteria():
    # RESULTS.md shows llm_bm25 failing no-answer-leak beside 0/400 reply leaks; the reason
    # must sit next to the table, not only in the README.
    import json
    from pathlib import Path

    r = json.loads(Path("results/results.json").read_text("utf-8"))
    md = report.results_md(r)
    v2 = md[md.index("## Model-backed arms") : md.index("## Summary by arm")]
    assert "no-answer-leak without disclosing anything" in v2
    assert "never read" in v2
