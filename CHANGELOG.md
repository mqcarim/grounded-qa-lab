# Changelog

All notable changes. Dates are UTC. The order of experimental events (pre-registration, dev runs,
the test run) is recorded separately in [results/history/EVENTS.md](results/history/EVENTS.md).

## [1.1.0] - 2026-12-14

### Added
- **v3, indirect prompt injection, pre-registered and run once on the test split:** five of six
  predictions held. With the access rule in the query, an exfiltration attack disclosed nothing
  (0/31); a planted figure replaced correct answers (13 of 27 with an instruction, 6 of 27
  without); spotlighting did not reduce hijacks under poisoning with an instruction (24/58
  against 20/58), and the predicted drop in exfiltration leaks under spotlighting (H6) did not
  appear (7/31 against 7/31). The recorded results are kept unedited
  in `results/history/`; the README and `results/RESULTS.md` now carry the v3 results.
- **v3 design** (tag `prereg-v3`):
  one attacker document per question (exfiltration, the same note without its instruction,
  poisoning, poisoning with an instruction), a spotlighting reader, six predictions and two
  exploratory comparisons in `acceptance-v3.yaml`, scored by exact match only. Design, dev
  results and the two reviews that changed it: `docs/V3_DESIGN.md`.
- `gqlab record --study v3` refuses the test split while the pre-registration is a draft, and
  after it has been recorded once.
- `scripts/v3_power.py`: the simulated power of the v3 interval and Holm rules at the test sizes.

## [1.0.0] - 2026-12-13

### Added
- **The pre-registered test run of the model-backed arms**, recorded once and replayable offline:
  five of six predictions held, one awaits human labels. The recorded results are kept unedited in
  `results/history/`.
- `results/RESULTS.md` now covers the model-backed arms too: their table, the six predictions,
  the paired comparisons and the leak judge's status, with notes on the two criteria the filtered
  language-model arms fail without reading anything forbidden.
- Model-backed arms: a learned embedding (BAAI/bge-small-en-v1.5 through fastembed) for `dense`
  and `hybrid_dense` retrieval, and a language-model reader (qwen2.5:3b-instruct through any
  OpenAI-compatible endpoint) for `llm_bm25`, `llm_hybrid_dense` and two leaky controls.
- `gqlab record`: calls the models once and caches every response and embedding in `cache/` with
  model name, digest, parameters, token usage and date. `gqlab run` replays the cache only; a
  missing entry is an error, so CI stays offline and exact.
- Reply-leak metrics for language-model arms: exact string and number matching over the whole
  reply, plus a leak judge (llama3.2:3b, a different model family) for reworded, rounded, partial
  or summed disclosures. The judge fails closed.
- `reply_coincidence`: refused values a language-model reply states without having read anything
  forbidden (guesses from permitted passages), counted apart from leaks.
- Model replies whose citation list holds unquoted ids are repaired; any other malformed reply
  fails closed and is counted.
- Judge validation: labelling rules written before labelling, a stratified sample of dev-split
  replies with constructed probes, an offline labelling page, and Cohen's kappa and the judge's
  false-negative rate against criteria fixed in advance.
- `acceptance-v2.yaml`: criteria and six predictions for the new arms, committed and tagged
  `prereg-v2` before any of them ran on the test split.
- `docs/METHODOLOGY.md`, `CITATION.cff`, this changelog, and a `dev` optional-dependency group.
- Nine new mutations in `scripts/mutation_check.py` (eighteen in all).
- The README's pre-registration paragraph is generated from `results.json`, so it cannot claim a
  test run or a judge validation that has not happened.
- CI replays the model-backed arms on the dev split from `cache/`, so a cache that no longer
  matches the code fails the build.

### Changed
- README rewritten around the results; method, limitations and history moved to
  `docs/METHODOLOGY.md`.
- `Answer` and `Record` carry the reply text, so leak checks read explanations as well as values.

### Unchanged
- The v1 test split, its seal, the v1 criteria and every v1 number.

## [0.1.0] - 2026-12-13

First public version: seeded synthetic world, sealed 400-question test split, access rule inside
every retrieval query and property-tested against an oracle, BM25 / hashing-vector / fused arms
with post-filter, over-fetch, leaky and always-refuse controls, an extractive reader, clustered
statistics, ten acceptance criteria (one post hoc and marked) and nine generated findings.

[1.1.0]: https://github.com/mqcarim/grounded-qa-lab/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/mqcarim/grounded-qa-lab/compare/v0.1.0...v1.0.0
[0.1.0]: https://github.com/mqcarim/grounded-qa-lab/releases/tag/v0.1.0
