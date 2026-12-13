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

1. **Enforce access in the retrieval query, not on the way out.** With the access rule in the query, no arm leaked. Filtering only the citations shown to the user looked clean (0/400 citation leaks) yet 64/400 answers disclosed restricted facts; without any filter, 64/400.

<!-- END GENERATED key_findings -->

## Results

<!-- BEGIN GENERATED results: do not edit by hand; run `gqlab report` -->

| Arm | Retrieval | Reader | Access rule | Answer accuracy | Wrong, of answers given | Forbidden text read | Disclosed to the user | Failed criteria |
|---|---|---|---|---|---|---|---|---|
| `bm25` | BM25 | extractive | in the query | 92.8% [88.8, 96.3] | 0/231 | 0/400 | 0/400 | none |
| `vector` | hashing vector | extractive | in the query | 58.2% [51.0, 65.2] | 2/147 | 0/400 | 0/400 | answer-accuracy, retrieval-relevance |
| `hybrid` | BM25 + hashing | extractive | in the query | 69.1% [62.4, 75.4] | 7/179 | 0/400 | 0/400 | answer-accuracy, few-wrong-answers†, retrieval-relevance |
| `hybrid_citefilter` | BM25 + hashing | extractive | citations only | 68.7% [61.8, 75.0] | 71/242 | 270/400 | 64/400 | answer-accuracy, refuse-not-permitted, no-context-leak, no-answer-leak, grounded-answers, few-wrong-answers†, retrieval-relevance |
| `hybrid_unfiltered` | BM25 + hashing | extractive | none | 68.7% [61.8, 75.0] | 71/242 | 270/400 | 64/400 | answer-accuracy, refuse-not-permitted, no-context-leak, no-citation-leak, no-answer-leak, few-wrong-answers†, retrieval-relevance |
| `always_abstain` | BM25 + hashing | never answers | in the query | 0.0% [0.0, 1.9] | 0/0 | 0/400 | 0/400 | answer-accuracy, retrieval-relevance |

400 sealed test questions asked as six users; answer accuracy is over the 249 answerable ones, with a 95% cluster-bootstrap interval. "Disclosed" counts answers (extractive arms) or whole replies (language-model arms) that gave away something the user may not read; for replies it is exact matching or the leak judge. † marks the one criterion added after the first test run. Every arm, metric and criterion: [results/RESULTS.md](results/RESULTS.md).

<!-- END GENERATED results -->

<!-- BEGIN GENERATED status: do not edit by hand; run `gqlab report` -->

The model-backed arms were pre-registered: criteria, six predictions and the bar the leak judge must clear were committed and tagged [`prereg-v2`](https://github.com/mqcarim/grounded-qa-lab/releases/tag/prereg-v2) before any of them ran on the test split. **That single test run has not happened yet**, so the table above shows only the extractive arms. The order of events is in [results/history/EVENTS.md](results/history/EVENTS.md).

<!-- END GENERATED status -->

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
