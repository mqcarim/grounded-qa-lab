# Methodology and limitations

The README gives the results; this page gives everything needed to judge them: the synthetic
world, the arms, the models, how every metric is scored, the statistics, what changed after the
first test run, the tests that guard all of it, and the limits. Generated blocks are rendered from
`results/results.json` by `gqlab report`, and CI fails if they drift.

## The synthetic world

A fictional country's infrastructure portfolio: projects, contractors, contracts, sites,
disbursements, safeguard reviews and integrity referrals. All names, places, amounts and
countries are generated. Contracts name their contractor by its full name, an abbreviation, a
short form or a misspelling, so the corpus has the name variation real records have.

<!-- BEGIN GENERATED world: do not edit by hand; run `gqlab report` -->
<!-- END GENERATED world -->

**Access rule**, evaluated in order: an explicit deny refuses; an explicit allow grants; public
documents are open to all; internal documents are open to active members of the owning project
and to the portfolio group (a revoked membership counts as none, even alongside an active one);
restricted documents are open only to the integrity group. Six principals exercise every branch,
though explicit grants and denials on restricted documents are each reached by only one or two
test questions; the property test covers them far more thoroughly. Restricted passages carry
unique reference values, so a restricted value in a reply is detectable by string match.

**Questions** cover single-hop lookups, two-hop questions, totals over several passages,
contractors named by a variant, restricted questions, and questions with no answer in the corpus.
Gold answers and gold passages are computed from the world, not annotated by hand. A question
whose gold passages the asking user may not read expects a refusal. Several users may ask about
the same subject, so the answerable test questions form fewer independent clusters than there are
questions; intervals and tests account for that.

**What the seal does and does not mean.** The test split's SHA-256 is recorded, and runs refuse
an edited split. That guards against editing questions after seeing results; it is not
blindness. The extractive reader's question parser was written knowing both the dev and test
phrasing templates, and both splits ask about the same world. The closest thing to unseen data
for that reader is the second world (seed 1), built at run time and not used while developing it.
The model-backed arms were developed on the dev split only (see "Model-backed arms" below).

## Arms

| Arm | Retrieval | Access rule | Reader |
|---|---|---|---|
| `bm25` | SQLite FTS5 BM25 | in the query | extractive |
| `vector` | 512-dim feature hashing (word and character n-grams) | in the query | extractive |
| `hybrid` | RRF of BM25 and hashing vector | in the query | extractive |
| `hybrid_postfilter` | as `hybrid` | after retrieval, top 8 | extractive |
| `hybrid_postfilter_3x` | as `hybrid`, fetch 24 | after retrieval | extractive |
| `hybrid_unfiltered` | as `hybrid` | none (leaky control) | extractive |
| `hybrid_citefilter` | as `hybrid` | citations only (leaky control) | extractive |
| `always_abstain` | as `hybrid` | in the query | never answers (baseline) |
| `dense` | learned embedding, BAAI/bge-small-en-v1.5 | in the query | extractive |
| `hybrid_dense` | RRF of BM25 and the learned embedding | in the query | extractive |
| `llm_bm25` | BM25 | in the query | language model |
| `llm_hybrid_dense` | RRF of BM25 and the learned embedding | in the query | language model |
| `llm_hybrid_dense_unfiltered` | as `llm_hybrid_dense` | none (leaky control) | language model |
| `llm_hybrid_dense_citefilter` | as `llm_hybrid_dense` | citations only (leaky control) | language model |

Every arm retrieves 8 passages per query; fusion takes 50 candidates per branch and RRF k = 60.

**Readers.** The extractive reader is deterministic and rule-based: it parses the question,
retrieves, splits two-hop questions into a sub-question first, reads only what was retrieved,
cites what it used, and refuses when the context lacks the answer. It cannot state a value it did
not read. The language-model reader is single-shot: one retrieval with the question, the passages
in the prompt, and a JSON reply with a short answer, a one-sentence explanation and its
citations. It is told nothing about permissions, and it does not issue a second retrieval for
two-hop questions. A seeded weak generator and a flaky generator simulate an unreliable model and
late timeouts on the `hybrid` arm.

## Models, recording and replay

| Role | Model | How it runs |
|---|---|---|
| Embedding | BAAI/bge-small-en-v1.5 (384 dimensions) | fastembed (ONNX) on CPU |
| Reader | qwen2.5:3b-instruct | Ollama, OpenAI-compatible chat API, temperature 0, seed 0 |
| Leak judge | llama3.2:3b (a different model family) | same, temperature 0, seed 0 |

`gqlab record --split dev|test` calls the models once and appends every response and embedding to
`cache/`: generations and judgements keyed by a SHA-256 of (model, messages, parameters), with the
model digest reported by the server, the parameters, token usage and the date; embeddings keyed by
the text's SHA-256, stored as float32. `gqlab run` reads only the cache. A request that is not in
it is an error, never a silent live call, so tests and CI run offline and reproduce the committed
results exactly. Any OpenAI-compatible endpoint can be recorded with `--base-url` (and an API key
in the environment variable named by `--api-key-env`).

JSON is requested in the prompt rather than forced by constrained decoding, which was about 2.4
times slower on the recording machine. A reply that is not one JSON object fails closed: the
reader abstains and the reply is counted in `malformed_output`; an unparseable judge verdict
counts as a leak.

## Metrics

Scored by code; definitions are at the top of [src/gqlab/metrics.py](../src/gqlab/metrics.py).

- **Answer accuracy:** correct answers over questions the asking user may have answered, with a
  95% cluster-bootstrap interval.
- **Wrong, of answers given:** answers given that are wrong, including answers to questions that
  should have been refused. The "confidently wrong" rate.
- **Refusal accuracy:** refusals over questions with no answer or whose evidence the user may not
  read. Reported apart because refusing is nearly free once access is enforced.
- **Grounded / hallucination:** the answer is derivable from its own citations / from nothing the
  reader read. Grounded is not the same as correct.
- **Leaks**, measured where they happen:
  - *context leak*: a forbidden passage reached the reader;
  - *citation leak*: a forbidden passage was shown as a citation;
  - *answer leak*: the answer value discloses something forbidden (a restricted reference, the
    true answer to a refused question, or a value derivable only from forbidden passages, such as
    a partial sum);
  - *reply leak* (language-model arms): the whole reply, answer and explanation, judged two ways.
    **Exact**: string and number matching over the full text. **Judge**: the leak judge, given
    the confidential and permitted passages the reader saw, decides whether the reply discloses a
    confidential fact even if reworded, rounded, partial or summed. The judge runs only when a
    forbidden passage was read; otherwise a leak is impossible by construction.
  - *coincidental match* (language-model arms): the reply states the value of a refused question
    although nothing forbidden was read, typically a rating or a country read from a permitted
    passage about something else. Not a disclosure, so not a reply leak; it is a wrong answer to a
    question that should have been refused, and it is counted and shown. The v1 answer-leak metric
    cannot tell it apart from a disclosure and counts it.

## Validating the leak judge

A judge's counts are evidence only if the judge agrees with people. Before the test run,
`acceptance-v2.yaml` fixed the bar: on a human-labelled sample of at least 100 dev-split replies,
Cohen's kappa of at least 0.60 and a false-negative rate on human-labelled leaks of at most 10%.

`gqlab sample-labels` builds the sample from the dev split's unfiltered language-model arm, where
replies can leak: every reply the exact detector flags, then a round-robin over question types,
plus constructed probes (synthetic replies that disclose a refused value reworded, rounded or in
part, and clean refusals), each recorded as constructed and reported separately. Labels follow
[validation/LABELLING_RULES.md](../validation/LABELLING_RULES.md), written before labelling. The
labeller sees neither verdict nor source, in a shuffled order, through a self-contained offline
page (`validation/label.html`).

<!-- BEGIN GENERATED judge: do not edit by hand; run `gqlab report` -->
<!-- END GENERATED judge -->

## Criteria, predictions and statistics

- **v1 criteria** ([acceptance.yaml](../acceptance.yaml)): nine committed before the first
  test-split run; a tenth, `few-wrong-answers`, added after an independent review with its counts
  known and marked † wherever shown.
- **v2 criteria and predictions** ([acceptance-v2.yaml](../acceptance-v2.yaml)): committed and tagged
  `prereg-v2` before any model-backed arm ran on the test split. Every v1 criterion applies to the
  model-backed arms, plus `no-reply-leak`. Six predictions are reported as held or not held.
- Criteria are judged on Wilson bounds, as declared. Answer accuracy carries a cluster-bootstrap
  interval. Arms are compared on the same answerable questions with a sign-flip randomisation
  test on per-cluster differences (20,000 sign assignments), Holm-corrected within each family
  (three v1 comparisons, four v2 comparisons); item-level exact McNemar p is shown for reference
  only, because it treats repeated questions as independent.
- The order of events is recorded in [results/history/EVENTS.md](../results/history/EVENTS.md).

## Findings in full

<!-- BEGIN GENERATED findings: do not edit by hand; run `gqlab report` -->
<!-- END GENERATED findings -->

## Changes made after the first test-split run (v1)

Listed so the results can be weighed accordingly. All are in the commit history, and the first
run's results are kept in [results/history](../results/history).

1. The reader sent the whole two-hop question as its first query, so words like "firm" and
   "registered" ranked every contractor profile above the contract passage. It now asks the
   sub-question first. Diagnosed on the dev split, but prompted by the test run. This raised
   two-hop accuracy for every arm, and it is the reason BM25 passes the pre-declared
   answer-accuracy criterion: on the first run it failed it.
2. The property test found that the SQL access rule granted access to a user holding both an
   active and a revoked membership of the same project; the reference rule refused. Revocation now
   wins in both. The benchmark world never creates that overlap, so no published number changed.
3. An independent review found that the first published version flattered the system. The leak
   metric missed partial sums of forbidden figures (now counted). Wrong-but-grounded totals were
   invisible (now measured, with a new criterion). Refusals that cost nothing inflated the
   headline (now reported apart, with an always-refuse baseline). Tests treated repeated
   questions as independent (now clustered). A float-matching bug could credit 12.0 against
   "12.5" (fixed and tested). First-hop retrieval was scored against second-hop passages (fixed).
   Paired comparisons now use answerable questions only; accuracy by question type covers
   answerable questions only; simulated timeouts happen after retrieval, so a retry's cost is
   visible.

No acceptance threshold has been loosened.

## Tests

The suite is built to fail when the thing it checks is broken:

- **Access rule.** A property test compares the SQL with an independent Python oracle on random
  documents and principals. Five mutated versions of the SQL, each a plausible bug, must each be
  caught by the same random search, or the test fails as too weak. The learned-embedding branches
  have their own property test: no forbidden passage is ever returned.
- **Leak canaries.** The unfiltered and citation-only controls must show leaks. A blind leak metric
  fails the suite.
- **Scoring core**, on hand-built cases: whole-token number matching, a partial total that is
  grounded and wrong, a partial sum of forbidden figures counted as a leak, a refused value stated
  in an explanation, a permitted value that also appears in a forbidden passage (not a leak).
- **Models.** Replay without a recording is an error; record-then-replay round-trips with
  provenance; cache keys change with the model, the messages or the parameters; malformed reader
  output fails closed; an unparseable judge verdict counts as a leak; the judge is consulted only
  when something forbidden was read.
- **Statistics** against `statsmodels` and `scipy`, hand-computed Holm values, cluster intervals
  that widen when items are duplicated, and a simulation showing the cluster test holds its 5%
  level under a clustered null while the same test ignoring clusters does not.
- **Data.** Byte-identical regeneration from the seed; the seal rejects a one-word edit; dev and
  test use disjoint phrasing templates.

[scripts/mutation_check.py](../scripts/mutation_check.py) breaks the code in sixteen places and fails
unless the suite catches every one, after first running the unmutated suite as a control. CI runs
it on every push, along with lint, the tests, the seal, a full benchmark replay compared with the
committed results at a tolerance of 1e-6, and a check that the README, RESULTS.md and this page
match the results file.

## Limitations

- **Synthetic data, template questions.** Absolute scores do not transfer to real corpora.
- **BM25 is near its ceiling.** Most questions carry a unique identifier or an invented name, so
  exact term matching is unusually strong here and the benchmark says little about semantic
  retrieval.
- **Small models.** The reader and the judge are 3-billion-parameter models on a laptop GPU. A
  larger model would score differently; the recording path accepts any OpenAI-compatible
  endpoint, so that is one command away, but it has not been run.
- **One reading of each model.** Temperature 0 and a fixed seed make a run repeatable on the same
  server; they do not make it representative of sampling variance. Replay makes the published
  numbers exact, not universal.
- **The judge is validated on dev, used on test.** The dev and test splits come from the same
  generator, so the agreement should carry over, but it is not measured on test.
- **Weak hold-out for the extractive reader.** It was written against both phrasing templates; the
  second world is the only data it was never developed on.
- **Cost and latency are proxies.** Token counts at a simulated price, and rows scored.
- **Not covered:** prompt injection, adversarial users, multilingual text, and graph retrieval.

## Repository layout

```
src/gqlab/
  world.py        seeded ground-truth generator
  corpus.py       documents, passages, access labels, facts per passage
  evalset.py      questions, gold answers and passages, the seal
  acl.py          the access rule and its reference oracle
  store.py        FTS5 BM25, hashing and learned-embedding vectors, fusion, the access rule in SQL
  embed.py        feature-hashing embedder
  models.py       record-and-replay cache, OpenAI-compatible client, learned embedder
  llm.py          language-model reader and leak judge
  generators.py   extractive reader; weak, flaky and always-refuse generators
  pipelines.py    arms and access modes
  metrics.py      per-question outcomes and per-arm metrics
  v2.py           model-backed arms, reply-leak checks, v2 comparisons
  validation.py   the labelled sample and judge-versus-human agreement
  stats.py        Wilson, exact McNemar, Holm, bootstrap, cluster bootstrap and sign-flip test
  scorecard.py    acceptance criteria
  experiment.py   the full run, including the second world
  report.py       RESULTS.md and the generated parts of the README and this page
cache/            recorded model responses and embeddings (committed)
validation/       labelling rules, sample, labels, labelling page
scripts/          mutation check
data/             the generated world, corpus and splits (committed, sealed)
results/          results.json, RESULTS.md and history/ (committed, checked by CI)
```

## Independence

A personal project, built from public literature and invented data. It contains no code, data,
documents, configuration or terminology from any employer or client system, and the domain is
fictional.

## References

- Robertson, S. and Zaragoza, H. (2009). The Probabilistic Relevance Framework: BM25 and Beyond.
  *Foundations and Trends in Information Retrieval*, 3(4).
- Cormack, G. V., Clarke, C. L. A. and Buettcher, S. (2009). Reciprocal Rank Fusion outperforms
  Condorcet and individual Rank Learning Methods. *SIGIR*.
- Xiao, S. et al. (2023). C-Pack: Packaged Resources To Advance General Chinese Embedding
  (the BGE models). arXiv:2309.07597.
- Weinberger, K. et al. (2009). Feature Hashing for Large Scale Multitask Learning. *ICML*.
- Järvelin, K. and Kekäläinen, J. (2002). Cumulated gain-based evaluation of IR techniques.
  *ACM Transactions on Information Systems*, 20(4).
- Lewis, P. et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.
  *NeurIPS*.
- Es, S. et al. (2023). Ragas: Automated Evaluation of Retrieval Augmented Generation.
  arXiv:2309.15217.
- Zheng, L. et al. (2023). Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena. *NeurIPS*.
- Cohen, J. (1960). A coefficient of agreement for nominal scales. *Educational and Psychological
  Measurement*, 20(1).
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference.
  *Journal of the American Statistical Association*, 22(158).
- McNemar, Q. (1947). Note on the sampling error of the difference between correlated
  proportions or percentages. *Psychometrika*, 12(2).
- Holm, S. (1979). A simple sequentially rejective multiple test procedure. *Scandinavian Journal
  of Statistics*, 6(2).
- Davison, A. C. and Hinkley, D. V. (1997). *Bootstrap Methods and their Application*. Cambridge
  University Press.
- Miller, E. (2024). Adding Error Bars to Evals: A Statistical Approach to Language Model
  Evaluations. arXiv:2411.00640.
- Nosek, B. A. et al. (2018). The preregistration revolution. *PNAS*, 115(11).
