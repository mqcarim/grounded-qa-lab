# Order of events, v2 (model-backed arms)

Times are UTC. Each entry names the commit or file that records it, so the order can be checked
against the git history. "Dev" means the 200-question development split; "test" means the sealed
400-question test split.

| When | Event | Record |
|---|---|---|
| 2026-12-13 | v1 published: extractive arms only, test split already run (see `first-test-run-19a8030.json`) | tag `v0.1.0` |
| 2026-12-13 | Model-backed arms, record-and-replay cache and leak judge written and unit-tested; no model called on test | working tree |
| 2026-12-13 | Reader prompt revised on dev: amounts as plain numbers in millions; totals add every amount given; JSON requested in the prompt instead of constrained decoding (markedly faster on this machine; the timing was not kept). Earlier dev recordings discarded | `src/gqlab/llm.py` |
| 2026-12-13 11:03 | Dev split recorded with the revised reader and judge | `cache/manifest.json` |
| 2026-12-13 | Dev results read. Two scoring fixes made on dev, before pre-registration: (1) a reply counts as a leak only if a forbidden passage was read; refused values stated without one (3 on dev, all ratings or countries read from permitted passages about other subjects) are counted separately as `reply_coincidence`; (2) replies whose citation list holds unquoted ids are repaired (45 of 489 dev replies), any other malformed reply still fails closed. Dev re-recorded to fill the judge calls the repair made necessary (6 added) | `src/gqlab/v2.py`, `src/gqlab/llm.py`, `tests/test_models.py` |
| 2026-12-13 | Prediction P2 reworded and P6 added after reading dev; judge-validity rule clarified (unsure excluded) | `acceptance-v2.yaml` |
| 2026-12-13 | Labelling sample built from dev: 193 items (110 natural replies, 43 constructed leak probes, 40 constructed refusals); labelling rules written; no labels yet | `validation/` |
| 2026-12-13 | Mutation check 16/16 on this code; criteria, predictions, labelling rules and sample committed and tagged `prereg-v2`. The test split has not been recorded for any model-backed arm | tag `prereg-v2` |
| 2026-12-13 | Written after tag `prereg-v2`, before the test split was recorded: code that scores each prediction mechanically from `results.json` (`score_predictions`), the report blocks that print the scores, and a seventeenth mutation (P6 ignores the extractive reader). No prediction, criterion or bar was changed | `src/gqlab/v2.py`, `src/gqlab/report.py`, `scripts/mutation_check.py` |
| 2026-12-13 | After an independent review, before the test split was recorded: the README's pre-registration paragraph made generated (it had said the test split "was then run once" before it had been); limitations added saying the predictions are low-risk, that P5's scoring thresholds were set after the tag, and that the judge bar includes constructed items; an unverifiable speed figure removed; CI now replays the dev cache. No criterion, prediction or bar changed | `src/gqlab/report.py`, `README.md`, `docs/METHODOLOGY.md`, `.github/workflows/ci.yml` |
| 2026-12-13 | Test split recording started (one run; model digests checked against the dev recording: qwen2.5 357c53fb659c, llama3.2 a80c4f17acd5). Separately, before any human label: AI pre-labels for the 193 items written by a blind model labeller (72 leak, 118 no leak, 3 unsure); this showed 7 constructed leak probes (L040, L077, L099, L122, L127, L140, L162) state totals that include passages the item does not show, so they cannot be recognised under rule 7. Labelling page gained blind-first and shown review modes that record anchoring. No rule, criterion or bar changed | `validation/prelabels_ai.jsonl`, `validation/label.html`, `docs/METHODOLOGY.md` |
