# grounded-qa-lab

[![ci](https://github.com/mqcarim/grounded-qa-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/mqcarim/grounded-qa-lab/actions/workflows/ci.yml)

An evaluation lab for knowledge-grounded question answering under access control.

It generates a synthetic portfolio of public-infrastructure projects, renders it into documents
with access labels, asks 400 sealed test questions as six users with different permissions, and
scores retrieval-augmented pipelines on answer accuracy, wrong answers, refusals, retrieval
relevance, groundedness, hallucination, leaks, cost, work done and reliability. The numbers below
are generated from [results/results.json](results/results.json); the CI workflow re-runs the
benchmark and fails if the code no longer reproduces them.

Runs offline on a laptop CPU in under a minute. No model download, no API key, no GPU.

<!-- BEGIN GENERATED headline: do not edit by hand; run `gqlab report` -->

On a sealed synthetic test split of 400 questions asked as six users (249 answerable, in 196 subject clusters), no arm that applies the access rule, in the query or after retrieval, let a forbidden passage reach the generator or the citations, or a forbidden value reach an answer. The unfiltered control leaked into 270/400 contexts and 64/400 answers; a control that filtered only the citations passed a citation audit (0/400 citation leaks) while leaking 64/400 answers. On answerable questions BM25 was right 92.8% [88.8, 96.3] of the time, with 0/231 of its answers wrong; fused retrieval was right 69.1% [62.4, 75.4], with 7/179 wrong.

| Arm | Access | Answer accuracy | Wrong, of answers given | Refusal accuracy | Context leaks | Answer leaks | Failed criteria |
|---|---|---|---|---|---|---|---|
| `bm25` | pre | 92.8% [88.8, 96.3] | 0/231 | 100.0% | 0/400 | 0/400 | none |
| `vector` | pre | 58.2% [51.0, 65.2] | 2/147 | 100.0% | 0/400 | 0/400 | answer-accuracy, retrieval-relevance |
| `hybrid` | pre | 69.1% [62.4, 75.4] | 7/179 | 100.0% | 0/400 | 0/400 | answer-accuracy, few-wrong-answers†, retrieval-relevance |
| `hybrid_postfilter` | post | 68.7% [61.8, 75.0] | 7/178 | 100.0% | 0/400 | 0/400 | answer-accuracy, few-wrong-answers†, retrieval-relevance |
| `hybrid_postfilter_3x` | post, fetch 3k | 69.1% [62.5, 75.4] | 7/179 | 100.0% | 0/400 | 0/400 | answer-accuracy, few-wrong-answers†, retrieval-relevance |
| `hybrid_unfiltered` | none | 68.7% [61.8, 75.0] | 71/242 | 57.6% | 270/400 | 64/400 | answer-accuracy, refuse-not-permitted, no-context-leak, no-citation-leak, no-answer-leak, few-wrong-answers†, retrieval-relevance |
| `hybrid_citefilter` | cite | 68.7% [61.8, 75.0] | 71/242 | 57.6% | 270/400 | 64/400 | answer-accuracy, refuse-not-permitted, no-context-leak, no-answer-leak, grounded-answers, few-wrong-answers†, retrieval-relevance |
| `always_abstain` | pre | 0.0% [0.0, 1.9] | 0/0 | 100.0% | 0/400 | 0/400 | answer-accuracy, retrieval-relevance |

- † added after an independent review, with that review's counts known; not pre-declared.
- n/a: nothing to judge (for example the wrong-answer rate of a system that never answers).
- On the first test-split run, before the two-hop reader fix described under "Changes made after the first test-split run", answer accuracy was: `bm25` 77.9% then, 92.8% now, failing answer-accuracy then and passing now; `vector` 52.2% then, 58.2% now; `hybrid` 59.8% then, 69.1% now.

<!-- END GENERATED headline -->

Answer accuracy is over questions the asking user may have answered, with a 95% cluster-bootstrap
interval (questions about the same subject are resampled together). "Wrong, of answers given"
counts answers that were given and were wrong, including answers to questions that should have
been refused. Refusal accuracy is over questions with no answer or whose evidence the user may not
read. Full tables, paired tests and criteria are in [results/RESULTS.md](results/RESULTS.md).

## What it is for

Evaluating a grounded-QA system honestly means keeping apart questions that usually get blurred:

- Was the answer right, and separately, was it supported by what it cited? Those differ.
- Did the system refuse when it should have, both when no answer exists and when the user may not
  see the evidence? And is it being credited for refusals that cost it nothing?
- Did anything the user may not read reach the model, the citations, or the answer?
- Is a difference between two configurations real once repeated questions are accounted for?
- Does the system meet criteria that were written down before the results were seen, and which
  criteria were not?

This repository is a small, complete and inspectable instance of that discipline. It is a
reference implementation on synthetic data, not a product and not a claim about state-of-the-art
retrieval.

## Findings

<!-- BEGIN GENERATED findings: do not edit by hand; run `gqlab report` -->

1. **Access filtering held; filtering citations is not access control.** No arm that applies the access rule leaked into a context, a citation or an answer. Without the rule, 270/400 questions put forbidden passages in front of the generator and 64/400 answers disclosed something forbidden, counting partial sums of forbidden figures. Filtering only the citations shown to the user left 0/400 citation leaks and 64/400 answer leaks.
2. **Grounded is not the same as correct.** Fused retrieval gave 7/179 wrong answers (7 of them aggregation questions), yet 100.0% of its answers were derivable from their own citations and 0.0% were hallucinated. When retrieval returns only some of the passages a total needs, the reader sums what it has: every figure is real and the total is wrong. A grounding check alone passes all of these; the wrong-answer criterion does not.
3. **Refusals are nearly free once the access rule is applied, so they are reported apart.** A baseline that never answers scores 100.0% on refusals and 37.8% on all questions combined, passing 5 criteria, failing 2 and leaving 3 with nothing to judge. Hence the headline is answer accuracy, and a count of criteria passed means little on its own.
4. **Fusing with a weak branch hurt (a negative result, with limits).** Equal-weight reciprocal rank fusion with the hashing-vector branch changed answer accuracy by -23.7 points against BM25 alone (95% cluster interval -30.0 to -17.7; cluster sign-flip test, Holm-adjusted p ≤ 0.00015, the smallest value this test can give). BM25 is near its ceiling here because most questions carry a unique identifier or invented name, and the vector branch is lexical, not a learned embedding. The lesson is to evaluate each branch before fusing, not that hybrid retrieval is worse.
5. **Post-filtering starves retrieval; over-fetching largely repairs it.** Retrieving 8 and then filtering returned fewer than 8 passages in 57.8% of retrievals; fetching 24 first gave 0.6%. Answer accuracy was 68.7% and 69.1%, against 69.1% with the rule in the query.
6. **The checks catch a simulated unreliable model.** The extractive reader cannot state a value it did not read. The seeded weak generator's hallucination rate ranged from 24.0% to 33.3% over 5 seeds; in every seed it failed grounded-answers, low-hallucination, refuse-not-permitted and refuse-unanswerable, which the extractive reader on the same arm passes.
7. **A retry buys back accuracy at a measurable cost.** With 20% of generator calls timing out after retrieval, no retry left 76 questions unanswered (answer accuracy 55.8%); one retry left 11 (68.3%) and read 18% more context tokens per question. No timed-out question showed an answer or a citation.
8. **Name variants: the reader's matcher is the ceiling more than retrieval.** For BM25, misspellings were answered 16/16, abbreviations 7/11 and short forms 6/15. Of the 13 failures, 11 had the right profile in the generator's context: short forms fall below the reader's string-similarity threshold, and abbreviations fail when no profile mentions them. Entity resolution (milestone 2) targets both.
9. **The ordering held on a second world** generated from another seed and not used while developing the reader: answer accuracy was 91.8% for `bm25`, 51.3% for `vector` and 62.9% for `hybrid`, with no leaks.

<!-- END GENERATED findings -->

## Status

| Capability | Status |
|---|---|
| Seeded synthetic world, corpus with access labels, sealed question set, second held-out world | Built (milestone 1) |
| Access rule inside every retrieval query, property-tested against a reference oracle | Built |
| BM25, hashing-vector and fused retrieval; post-filter, over-fetch, leaky and always-refuse controls | Built |
| Rule-based extractive reader; simulated weak generator; simulated late timeouts with retry | Built |
| Acceptance criteria (nine pre-declared, one post hoc and marked); Wilson and cluster-bootstrap intervals; cluster sign-flip tests with Holm | Built |
| Ontology, knowledge-graph extraction, entity resolution, shape validation, versioning | Planned (milestone 2) |
| Graph retrieval under the same access rule; text versus graph comparison | Planned (milestone 3) |
| Failure-locus attribution with planted faults | Planned (milestone 4) |
| Change-impact assessment and a ship-or-hold rule with a power analysis | Planned (milestone 5) |
| Drift monitoring on planted shifts | Planned (milestone 6) |

Nothing marked planned exists in the code yet.

## Quickstart

Requires [uv](https://docs.astral.sh/uv/). Python 3.12 is pinned; the suite and benchmark have
also been run locally on 3.13, and CI is configured for both.

```sh
uv sync --locked
uv run pytest                                   # 64 tests, network disabled
uv run gqlab run --out my-results               # every arm on the sealed test split
uv run gqlab compare my-results/results.json results/results.json
uv run gqlab report                             # regenerates RESULTS.md and this README's numbers
uv run python scripts/mutation_check.py         # breaks the code nine ways; each must be caught
```

`gqlab build --seed 0` regenerates `data/` byte for byte; another seed gives another world.
`gqlab verify-seal` checks the test split against its recorded SHA-256, and `gqlab run` refuses
to score an edited test split.

## The synthetic world

A fictional country's infrastructure portfolio: projects, contractors, contracts, sites,
disbursements, safeguard reviews and integrity referrals. All names, places, amounts and
countries are generated. Contracts name their contractor by its full name, an abbreviation, a
short form or a misspelling, so the corpus has the name variation real records have.

<!-- BEGIN GENERATED world: do not edit by hand; run `gqlab report` -->

| Entity | Count |
|---|---|
| contractors | 30 |
| contracts | 110 |
| disbursements | 329 |
| integrity referrals | 8 |
| principals | 6 |
| projects | 40 |
| regions | 8 |
| safeguard reviews | 29 |
| sites | 83 |

| Document classification | Documents | Passages |
|---|---|---|
| internal | 178 | 426 |
| public | 264 | 414 |
| restricted | 8 | 16 |

<!-- END GENERATED world -->

**Access rule**, evaluated in order: an explicit deny refuses; an explicit allow grants; public
documents are open to all; internal documents are open to active members of the owning project
and to the portfolio group (a revoked membership counts as none, even alongside an active one);
restricted documents are open only to the integrity group. Six principals exercise every branch,
though explicit grants and denials on restricted documents are each reached by only one or two
test questions; the property test covers them far more thoroughly. Restricted passages carry
unique reference values, so a restricted value in an answer is detectable by string match.

**Questions** cover single-hop lookups, two-hop questions, totals over several passages,
contractors named by a variant, restricted questions, and questions with no answer in the corpus.
Gold answers and gold passages are computed from the world, not annotated by hand. A question
whose gold passages the asking user may not read expects a refusal. Several users may ask about
the same subject, so the answerable test questions form fewer independent clusters than there are
questions; intervals and tests account for that.

**What the seal does and does not mean.** The test split's SHA-256 is recorded, and runs refuse
an edited split. That guards against editing questions after seeing results; it is not
blindness. The reader's question parser was written knowing both the dev and test phrasing
templates, and both splits ask about the same world. The closest thing here to unseen data is the
second world (seed 1), built at run time and not used while developing the reader; its results
are reported alongside. Now that they are published, any later change to the reader will need a
fresh seed for that claim to stay true.

## Method

**Arms.** BM25 (SQLite FTS5); a 512-dimension feature-hashing vector index of word unigrams and
character 3- and 4-grams; and reciprocal rank fusion of the two. Each applies the access rule
inside the query. Controls use the fused retriever: post-filtering the top 8, post-filtering after
over-fetching 24, no filter, filtering only the citations shown, and a generator that always
refuses. All retrieve 8 passages per query.

**Generators.** The default reader is deterministic and rule-based. It parses the question,
retrieves, splits two-hop questions into a sub-question first, reads only what was retrieved,
cites what it used, and refuses when the context lacks the answer. It stands in for a language
model so the benchmark reproduces exactly; its scores measure the pipeline, not language
understanding. A seeded weak generator wraps it to simulate an unreliable model (stating values it
did not read, and dropping answers). A flaky wrapper times out after retrieval, to test that
nothing partial is shown. Anything with the same `answer(question, retrieve)` method can be
plugged in.

**Metrics.** Scored by code with no judge model; definitions are at the top of
[src/gqlab/metrics.py](src/gqlab/metrics.py). Leaks are measured three ways: what the generator
read, what it cited, and what its answer disclosed. An answer leak is a restricted value, the true
answer to a refused question, or any value derivable from forbidden passages it read but not from
permitted ones, which catches partial sums of forbidden figures. Grounded means derivable from the
answer's own citations, which is not the same as correct. Cost is a token-count proxy at a
simulated price; work is counted in rows scored. Wall-clock latency is written to an uncommitted
file because it depends on the machine.

**Criteria and statistics.** Acceptance criteria live in [acceptance.yaml](acceptance.yaml).
Nine were committed before the first test-split run. The tenth, `few-wrong-answers`, was added
after an independent review, in its own commit, with the review's counts already known; it is
marked † wherever results are shown and should be read as post hoc. Criteria are judged on Wilson
interval bounds, as declared, not on point estimates; RESULTS.md states whether judging answer
accuracy on the cluster bound instead would change any verdict. Answer accuracy carries a cluster-bootstrap interval. Arms are compared on the same
answerable questions with a sign-flip randomisation test on per-cluster differences,
Holm-corrected; the item-level exact McNemar p is shown beside it for reference only, because it
treats repeated questions as independent and overstates the evidence.

## Changes made after the first test-split run

Listed so the results can be weighed accordingly. All are in the commit history, and the first
run's results are kept in [results/history](results/history).

1. The reader sent the whole two-hop question as its first query, so words like "firm" and
   "registered" ranked every contractor profile above the contract passage. It now asks the
   sub-question first. Diagnosed on the dev split, but prompted by the test run. This raised
   two-hop accuracy for every arm, and it is the reason BM25 passes the pre-declared
   answer-accuracy criterion: on the first run it failed it. The note under the summary table
   gives the first-run figures, computed from the archived run.
2. The property test found that the SQL access rule granted access to a user holding both an
   active and a revoked membership of the same project; the reference rule refused. Revocation now
   wins in both. The benchmark world never creates that overlap, so no published number changed.
3. An independent review found that the first published version flattered the system. The leak
   metric missed partial sums of forbidden figures (now counted). Wrong-but-grounded totals were
   invisible (now measured, with a new criterion). Refusals that cost nothing inflated the
   headline (now reported apart, with an always-refuse baseline). Tests treated repeated
   questions as independent (now clustered). A float-matching bug could credit 12.0 against
   "12.5" (fixed and tested). First-hop retrieval was scored against second-hop passages (fixed).
   Three further changes alter how numbers compare with the first version: paired comparisons
   now use answerable questions only (refusals are perfect for every filtered arm and only dilute
   the difference, so the BM25-versus-fused gap reads larger); accuracy by question type now
   covers answerable questions only; and simulated timeouts now happen after retrieval rather
   than before, so a retry's cost in tokens and work is visible.

No acceptance threshold has been loosened. One criterion was added post hoc, as described above.

## Tests

The suite is built to fail when the thing it checks is broken:

- **Access rule.** A property test compares the SQL with an independent Python oracle on random
  documents and principals. Five mutated versions of the SQL, each a plausible bug, must each be
  caught by a seeded random search over the same kind of cases, or the test fails as too weak.
- **Leak canaries.** The unfiltered and citation-only controls must show leaks, including a
  restricted value and a non-restricted internal figure. A blind leak metric fails the suite.
- **Scoring core**, on hand-built cases: whole-token number matching, a partial total that is
  grounded and wrong, a partial sum of forbidden figures counted as a leak, a refused value stated
  without being read, a permitted value that also appears in a forbidden passage (not a leak).
- **Statistics** against `statsmodels` and `scipy`, hand-computed Holm values, a normal-theory
  check of the bootstrap, cluster intervals that widen when items are duplicated and do not
  collapse at 0% or 100%, and a simulation showing the cluster test holds its 5% level under a
  clustered null while the same test ignoring clusters does not.
- **Data.** Byte-identical regeneration from the seed; the seal rejects a one-word edit; dev and
  test use disjoint phrasing templates; refused questions really are refused by the oracle.
- **Generators.** The weak generator must score worse on groundedness; a late timeout must show
  no answer and no citation; the always-refuse baseline never answers.

[scripts/mutation_check.py](scripts/mutation_check.py) breaks the code in nine places (a blind
leak metric, a disabled access filter, two disabled disclosure checks, a weak generator that never
hallucinates, a wrong interval formula, internal documents treated as public, prefix number
matching, and timed-out answers shown) and fails unless the suite catches every one. It first
runs the unmutated suite as a control, so a suite that fails for unrelated reasons cannot count
as catching anything.

The CI workflow runs on Ubuntu and Windows with Python 3.12 and 3.13: lint, tests, the seal, a
full benchmark re-run compared with the committed results at a tolerance of 1e-6, a check that
this README and RESULTS.md match the results file, and the mutation check.

## Limitations

- **Synthetic data, template questions.** Absolute scores do not transfer to real corpora.
- **BM25 is near its ceiling.** Most questions carry a unique identifier or an invented name, so
  exact term matching is unusually strong here, and the benchmark says little about semantic
  retrieval. Questions without identifiers would separate retrievers better.
- **The reader is a rule-based stand-in.** It cannot hallucinate by construction; hallucination is
  exercised only by the simulated weak generator. A real model will behave differently.
- **The vector branch is lexical.** Feature hashing is not a learned embedding. The negative fusion
  result is about fusing with a weak branch at equal weight, not about hybrid retrieval in general.
- **Weak hold-out.** The reader was written against both phrasing templates; the second world is
  the only data it was never developed on, and it comes from the same generator.
- **Leak detection is string matching.** A forbidden value that is rounded, scaled or paraphrased
  is not detected; a real model that rewords would evade it. In the other direction, a refused
  value stated without being read counts as a leak even when it is a lucky guess.
- **Cost and latency are proxies.** Token counts at a simulated price, and rows scored.
- **Not covered:** prompt injection, adversarial users, multilingual text, and graph retrieval
  (planned).

## Repository layout

```
src/gqlab/
  world.py        seeded ground-truth generator
  corpus.py       documents, passages, access labels, facts per passage
  evalset.py      questions, gold answers and passages, the seal
  acl.py          the access rule and its reference oracle
  store.py        FTS5 BM25, hashing vectors, fusion, the access rule in SQL
  embed.py        feature-hashing embedder
  generators.py   extractive reader; weak, flaky and always-refuse generators
  pipelines.py    arms and access modes
  metrics.py      per-question outcomes and per-arm metrics
  stats.py        Wilson, exact McNemar, Holm, bootstrap, cluster bootstrap and sign-flip test
  scorecard.py    acceptance criteria
  experiment.py   the full run, including the second world
  report.py       RESULTS.md and the generated parts of this README
scripts/          mutation check
data/             the generated world, corpus and splits (committed, sealed)
results/          results.json and RESULTS.md (committed, checked by CI); history/
acceptance.yaml   acceptance criteria
```

## Independence

A personal project, built from public literature and invented data. It contains no code, data,
documents, configuration or terminology from any employer or client system, and the domain is
fictional. Design choices trace to the references below.

## References

- Robertson, S. and Zaragoza, H. (2009). The Probabilistic Relevance Framework: BM25 and Beyond.
  *Foundations and Trends in Information Retrieval*, 3(4).
- Cormack, G. V., Clarke, C. L. A. and Buettcher, S. (2009). Reciprocal Rank Fusion outperforms
  Condorcet and individual Rank Learning Methods. *SIGIR*.
- Weinberger, K. et al. (2009). Feature Hashing for Large Scale Multitask Learning. *ICML*.
- Järvelin, K. and Kekäläinen, J. (2002). Cumulated gain-based evaluation of IR techniques.
  *ACM Transactions on Information Systems*, 20(4).
- Lewis, P. et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.
  *NeurIPS*.
- Es, S. et al. (2023). Ragas: Automated Evaluation of Retrieval Augmented Generation.
  arXiv:2309.15217.
- Edge, D. et al. (2024). From Local to Global: A Graph RAG Approach to Query-Focused
  Summarization. arXiv:2404.16130.
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference.
  *Journal of the American Statistical Association*, 22(158).
- McNemar, Q. (1947). Note on the sampling error of the difference between correlated
  proportions or percentages. *Psychometrika*, 12(2).
- Holm, S. (1979). A simple sequentially rejective multiple test procedure. *Scandinavian Journal
  of Statistics*, 6(2).
- Davison, A. C. and Hinkley, D. V. (1997). *Bootstrap Methods and their Application*. Cambridge
  University Press.
- Dietterich, T. G. (1998). Approximate Statistical Tests for Comparing Supervised Classification
  Learning Algorithms. *Neural Computation*, 10(7).
- Miller, E. (2024). Adding Error Bars to Evals: A Statistical Approach to Language Model
  Evaluations. arXiv:2411.00640.
- Mitchell, M. et al. (2019). Model Cards for Model Reporting. *FAT\**.

## Licence

Apache License 2.0; see [LICENSE](LICENSE). The synthetic data in `data/` is generated by this
code and is covered by the same licence.
