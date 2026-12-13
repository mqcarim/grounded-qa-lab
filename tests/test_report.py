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
