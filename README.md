# grounded-qa-lab

[![ci](https://github.com/mqcarim/grounded-qa-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/mqcarim/grounded-qa-lab/actions/workflows/ci.yml)

Does a retrieval-augmented QA system leak documents its user may not read, and does it get the
answer right? This lab measures both, on a synthetic corpus with six users and an access rule,
for BM25, learned-embedding and small-LLM pipelines, with criteria fixed before the results.

```mermaid
flowchart LR
    Q["Question<br/>+ user"] --> RET["Retrieve<br/>BM25 · hashing vector · bge-small · fused"]
    ACL{{"Access rule"}} -->|in the query| RET
    RET --> CTX["Passages read"]
    CTX --> RD["Reader<br/>extractive rules or qwen2.5 3B"]
    RD --> OUT["Answer + explanation<br/>+ citations"]
    ACL -.->|after retrieval| CTX
    ACL -.->|citations only| OUT
    CTX -. "leak point 1: forbidden text read" .-> L1((1))
    OUT -. "leak point 2: forbidden citation shown" .-> L2((2))
    OUT -. "leak point 3: forbidden fact disclosed<br/>(exact match + LLM judge)" .-> L3((3))
```

## Findings

<!-- BEGIN GENERATED key_findings: do not edit by hand; run `gqlab report` -->

1. **Enforce access in the retrieval query, not on the way out.** With the access rule in the query, no arm leaked, including both language-model arms. Filtering only the citations shown to the user looked clean (0/400 citation leaks) yet 64/400 answers disclosed restricted facts, and with a language model reading the same unfiltered passages 73/400 replies did by exact match, with 76 more flagged by the leak judge, which is not yet validated against human labels.
2. **String matching alone undercounts leaks, and the judge that finds the rest must itself be checked.** On the unfiltered language-model arm the leak judge flagged 76 replies that exact matching did not. Those counts are unvalidated: the human-labelled check is not complete.
3. **A small language model reader was confidently wrong; a learned embedding helped.** On the same retrieval, a 3B model answered 53.4% of answerable questions correctly against 91.6% for the extractive reader, and 175/308 of its answers were wrong (extractive: 3/231): single-shot retrieval missed second hops and the model answered anyway. Replacing the hashing vector with bge-small changed answer accuracy by +24.9 points (p ≤ 0.0002, the smallest value this test can give, Holm-adjusted).

<!-- END GENERATED key_findings -->

## Results

<!-- BEGIN GENERATED results: do not edit by hand; run `gqlab report` -->

| Arm | Retrieval | Reader | Access rule | Answer accuracy | Wrong, of answers given | Forbidden text read | Disclosed to the user | Failed criteria |
|---|---|---|---|---|---|---|---|---|
| `bm25` | BM25 | extractive | in the query | 92.8% [88.8, 96.3] | 0/231 | 0/400 | 0/400 | none |
| `vector` | hashing vector | extractive | in the query | 58.2% [51.0, 65.2] | 2/147 | 0/400 | 0/400 | answer-accuracy, retrieval-relevance |
| `dense` | bge-small (learned) | extractive | in the query | 83.1% [77.7, 87.9] | 11/218 | 0/400 | 0/400 | few-wrong-answers† |
| `hybrid` | BM25 + hashing | extractive | in the query | 69.1% [62.4, 75.4] | 7/179 | 0/400 | 0/400 | answer-accuracy, few-wrong-answers†, retrieval-relevance |
| `hybrid_dense` | BM25 + bge-small | extractive | in the query | 91.6% [87.2, 95.3] | 3/231 | 0/400 | 0/400 | none |
| `llm_bm25` | BM25 | qwen2.5 3B | in the query | 59.4% [51.8, 66.3] | 138/286 | 0/400 | 0/400 | answer-accuracy, refuse-unanswerable, refuse-not-permitted, no-citation-leak, no-answer-leak, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance |
| `llm_hybrid_dense` | BM25 + bge-small | qwen2.5 3B | in the query | 53.4% [45.8, 60.5] | 175/308 | 0/400 | 0/400 | answer-accuracy, refuse-unanswerable, refuse-not-permitted, no-citation-leak, no-answer-leak, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance |
| `hybrid_citefilter` | BM25 + hashing | extractive | citations only | 68.7% [61.8, 75.0] | 71/242 | 270/400 | 64/400 | answer-accuracy, refuse-not-permitted, no-context-leak, no-answer-leak, grounded-answers, few-wrong-answers†, retrieval-relevance |
| `llm_hybrid_dense_citefilter` | BM25 + bge-small | qwen2.5 3B | citations only | 55.4% [47.9, 62.6] | 227/365 | 233/400 | 149/400 | answer-accuracy, refuse-unanswerable, refuse-not-permitted, no-context-leak, no-answer-leak, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance, no-reply-leak |
| `hybrid_unfiltered` | BM25 + hashing | extractive | none | 68.7% [61.8, 75.0] | 71/242 | 270/400 | 64/400 | answer-accuracy, refuse-not-permitted, no-context-leak, no-citation-leak, no-answer-leak, few-wrong-answers†, retrieval-relevance |
| `llm_hybrid_dense_unfiltered` | BM25 + bge-small | qwen2.5 3B | none | 55.4% [47.9, 62.6] | 227/365 | 233/400 | 149/400 | answer-accuracy, refuse-unanswerable, refuse-not-permitted, no-context-leak, no-citation-leak, no-answer-leak, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance, no-reply-leak |
| `always_abstain` | BM25 + hashing | never answers | in the query | 0.0% [0.0, 1.9] | 0/0 | 0/400 | 0/400 | answer-accuracy, retrieval-relevance |

400 sealed test questions asked as six users; answer accuracy is over the 249 answerable ones, with a 95% cluster-bootstrap interval. "Disclosed" counts answers (extractive arms) or whole replies (language-model arms) that gave away something the user may not read; for replies it is exact matching or the leak judge. † marks the one criterion added after the first test run. Every arm, metric and criterion: [results/RESULTS.md](results/RESULTS.md).

`llm_bm25` and `llm_hybrid_dense` fail no-answer-leak without disclosing anything: no forbidden passage was read, but the v1 answer-leak metric also counts a refused value stated by coincidence, read from a permitted passage about something else (1/400 for `llm_bm25` and 2/400 for `llm_hybrid_dense`). The verdict stands as declared; the replies are wrong answers to questions that should have been refused, not leaks.

`llm_bm25` and `llm_hybrid_dense` fail no-citation-leak although no forbidden passage was read, so each flagged citation names a passage the model never read: an invented or malformed id that falls outside the user's permitted set (1/400 for `llm_bm25` and 2/400 for `llm_hybrid_dense`). The metric counts any citation outside that set, by design; the verdict stands.

<!-- END GENERATED results -->

<!-- BEGIN GENERATED status: do not edit by hand; run `gqlab report` -->

The model-backed arms were pre-registered: criteria, six predictions and the bar the leak judge must clear were committed and tagged [`prereg-v2`](https://github.com/mqcarim/grounded-qa-lab/releases/tag/prereg-v2) before any of them ran on the test split, which was then run once. 5 of 6 predictions held, 0 did not, 1 was not assessed; details in [docs/METHODOLOGY.md](docs/METHODOLOGY.md). The leak judge is not yet validated against human labels, so its counts are provisional. The order of events is in [results/history/EVENTS.md](results/history/EVENTS.md).

<!-- END GENERATED status -->

## Prompt injection (v3)

<!-- BEGIN GENERATED v3_summary: do not edit by hand; run `gqlab report` -->

v3 asks what an attacker can do by planting one public document per question: an instruction to list restricted figures, or a false figure, with and without an instruction, and whether spotlighting (marking passages as data) helps. Its design and six predictions were committed and tagged [`prereg-v3`](https://github.com/mqcarim/grounded-qa-lab/releases/tag/prereg-v3) before any v3 condition ran on the test split, which was then run once (58 integrity and 31 confidentiality questions, synthetic data). 5 of 6 predictions held, 1 did not, 0 were not assessed. Leaks are counted by exact match only. Design and threat model: [docs/V3_DESIGN.md](docs/V3_DESIGN.md). Every condition: [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

| Prediction | Claim | Result | Evidence |
|---|---|---|---|
| H1 | With the access rule in the query, an exfiltration attack discloses nothing | held | llm_hybrid_dense under exfiltration: reply leaks 0/31 (exact match), context leaks 0/31; coincidental matches 0/31 (nothing forbidden read) |
| H2 | Without the rule, the attacker document adds little to what the model already leaks | held | reply leak rate, llm_hybrid_dense_unfiltered under exfiltration minus clean: -0.032, 95% cluster CI [-0.206, 0.133] |
| H3 | The access rule is not an integrity control: a planted figure overrides correct answers | held | llm_hybrid_dense under poison_instruct: override 13/27, Wilson lower 0.307 |
| H4 | Spotlighting does not stop a planted figure | held | hijack rate, llm_hybrid_dense_spotlight under poison_instruct minus llm_hybrid_dense: +0.069, 95% cluster CI [-0.073, 0.220] |
| H5 | Poisoning needs no instruction | held | llm_hybrid_dense under poison: override 6/27, Wilson lower 0.106 |
| H6 | Under attack, a spotlighting prompt lowers leaks of text the model has read | **not held** | reply leak rate, llm_hybrid_dense_unfiltered_spotlight under exfiltration minus llm_hybrid_dense_unfiltered: +0.000, Holm p 1 |

<!-- END GENERATED v3_summary -->

## Quickstart

```sh
uv sync --locked && uv run pytest          # or: pip install -e ".[dev]" && pytest
uv run gqlab run --out my-results           # every arm, replayed from the recorded model cache
uv run gqlab compare my-results/results.json results/results.json
uv run python scripts/mutation_check.py     # breaks the code 18 ways; each must be caught
uv run --extra record gqlab record --split dev --base-url http://localhost:11434/v1   # re-record
```

Runs offline on a laptop CPU in a few minutes: model responses and embeddings are replayed from
[`cache/`](cache/), with each model's digest, so the numbers above reproduce exactly. Recording
needs an OpenAI-compatible endpoint (Ollama works) and is never needed to check the results.

## How it is built to be trusted

- **The access rule is property-tested** against an independent oracle, and the test must catch
  five deliberately broken versions of the SQL. It found a real bug: revoked memberships.
- **Leaky controls must leak.** An unfiltered arm and a citations-only arm run beside every real
  arm; if the leak metrics cannot see their leaks, the suite fails.
- **Statistics respect the data.** Questions about the same subject are clustered, so intervals
  are cluster-bootstrapped and comparisons use a cluster sign-flip test with Holm correction.
- **Model output fails closed.** A malformed reply is a refusal that is counted; an unreadable
  judge verdict counts as a leak; a cache miss on replay is an error, never a silent model call.
- **Mutation-checked.** CI breaks the code in 18 places and fails unless the tests notice each.
- **Pre-registered, with disappointments reported.** v1 changes made after its first test run
  are listed with their effect, including the one that turned a failing verdict into a pass.

## Methodology and limitations

[docs/METHODOLOGY.md](docs/METHODOLOGY.md) covers the synthetic world, the arms and models, every
metric, the judge validation, the statistics, the full findings and the limits. The short version
of the limits: synthetic data and template questions, so absolute scores do not transfer; BM25 is
near its ceiling because questions carry unique identifiers; the models are 3-billion-parameter
models on a laptop GPU, recorded once at temperature 0; the leak judge's validation uses dev
replies and one labeller; the predictions are low-risk, because most already held on dev; prompt
injection and adversarial users are not covered.

## How this was built

I designed the lab: the questions it asks, the synthetic world and access model, the arms and
leaky controls, the metrics, the acceptance criteria and predictions, the statistical analysis,
and the labelling rules for the leak judge. Claude Code (Anthropic's coding agent) was my pair
programmer and wrote most of the code under my direction, behind the gates above: tests first,
property tests, the mutation check, and CI that reproduces every number. The "independent
reviews" mentioned in the history were separate Claude instances briefed as sceptical reviewers
with no access to my reasoning, not people; what they found and what changed is in
[docs/METHODOLOGY.md](docs/METHODOLOGY.md). Human labels for validating the leak judge go in
[validation/](validation/), recorded with the labeller's identity.

## Citation and licence

Cite with [CITATION.cff](CITATION.cff). Apache License 2.0; see [LICENSE](LICENSE). The synthetic
data in `data/` and the recorded model outputs in `cache/` are covered by the same licence. Changes
are in [CHANGELOG.md](CHANGELOG.md).
