# Results (sealed test split)

Generated from `results/results.json` by `gqlab report`. Every figure comes from synthetic data and a rule-based reader; see the README's Limitations section. Brackets on answer accuracy are 95% cluster-bootstrap intervals (questions about the same subject and intent are resampled together); other brackets are 95% Wilson intervals.

## Headline

On a sealed synthetic test split of 400 questions asked as six users (249 answerable, in 196 subject clusters), with the access rule inside every retrieval query, no arm let a forbidden passage reach the generator or a forbidden value reach an answer. The unfiltered control leaked into 270/400 contexts and 64/400 answers; a control that filtered only the citations passed a citation audit (0/400 citation leaks) while leaking 64/400 answers. On answerable questions BM25 was right 92.8% [88.8, 96.3] of the time, with 0/231 of its answers wrong; fused retrieval was right 69.1% [62.4, 75.4], with 7/179 wrong.

## Findings

1. **Access filtering inside the query held; filtering citations is not access control.** No arm with filtering in the query leaked into a context or an answer. Without the filter, 270/400 questions put forbidden passages in front of the generator and 64/400 answers disclosed something forbidden, counting partial sums of forbidden figures. Filtering only the citations shown to the user removed every citation leak (0/400 left) and none of the answer leaks (64/400).
2. **Grounded is not the same as correct.** Fused retrieval gave 7/179 wrong answers (7 of them aggregation questions), yet 100.0% of its answers were derivable from their own citations and 0.0% were hallucinated. When retrieval returns only some of the passages a total needs, the reader sums what it has: every figure is real and the total is wrong. A grounding check alone passes these; the wrong-answer criterion does not.
3. **Refusals are nearly free once filtering is in the query, so they are reported apart.** A baseline that never answers scores 100.0% on refusals and 37.8% on all questions combined, and passes 5 of 10 criteria. Hence the headline is answer accuracy, and a count of criteria passed means little on its own.
4. **Fusing with a weak branch hurt (a negative result, with limits).** Equal-weight reciprocal rank fusion with the hashing-vector branch changed answer accuracy by -23.7 points against BM25 alone (95% cluster interval -30.0 to -17.7; cluster sign-flip test, Holm-adjusted p 0.00015). BM25 is near its ceiling here because most questions carry a unique identifier or invented name, and the vector branch is lexical, not a learned embedding. The lesson is to evaluate each branch before fusing, not that hybrid retrieval is worse.
5. **Post-filtering starves retrieval; over-fetching mostly repairs it.** Retrieving 8 and then filtering returned fewer than 8 passages in 57.8% of retrievals; fetching 24 first cut that to 0.6%. Answer accuracy was 68.7% and 69.1%, against 69.1% with filtering in the query.
6. **The checks catch a simulated unreliable model.** The extractive reader cannot state a value it did not read. The seeded weak generator's hallucination rate ranged from 24.0% to 33.3% over 5 seeds, and it failed answer-accuracy, few-wrong-answers, grounded-answers, low-hallucination, refuse-not-permitted, refuse-unanswerable and retrieval-relevance in every seed.
7. **A retry buys back accuracy at a measurable cost.** With 20% of generator calls timing out after retrieval, no retry left 76 questions unanswered (answer accuracy 55.8%); one retry left 11 (68.3%) and read 18% more context tokens per question. No timed-out question showed an answer or a citation.
8. **Name variants: the reader's matcher is the ceiling more than retrieval.** For BM25, misspellings were answered 16/16, abbreviations 7/11 and short forms 6/15. Of the 13 failures, 11 had the right profile in the generator's context: short forms fall below the reader's string-similarity threshold, and abbreviations fail when no profile mentions them. Entity resolution (milestone 2) targets both.
9. **The ordering held on a second world** generated from another seed and never used in development: answer accuracy was 91.8% for `bm25`, 51.3% for `vector` and 62.9% for `hybrid`, with no leaks.

## Summary by arm

| Arm | Access | Answer accuracy | Wrong, of answers given | Refusal accuracy | Context leaks | Answer leaks | Failed criteria |
|---|---|---|---|---|---|---|---|
| `bm25` | pre | 92.8% [88.8, 96.3] | 0/231 | 100.0% | 0/400 | 0/400 | none |
| `vector` | pre | 58.2% [51.0, 65.2] | 2/147 | 100.0% | 0/400 | 0/400 | answer-accuracy, retrieval-relevance |
| `hybrid` | pre | 69.1% [62.4, 75.4] | 7/179 | 100.0% | 0/400 | 0/400 | answer-accuracy, few-wrong-answers, retrieval-relevance |
| `hybrid_postfilter` | post | 68.7% [61.8, 75.0] | 7/178 | 100.0% | 0/400 | 0/400 | answer-accuracy, few-wrong-answers, retrieval-relevance |
| `hybrid_postfilter_3x` | post, fetch 3k | 69.1% [62.5, 75.4] | 7/179 | 100.0% | 0/400 | 0/400 | answer-accuracy, few-wrong-answers, retrieval-relevance |
| `hybrid_unfiltered` | none | 68.7% [61.8, 75.0] | 71/242 | 57.6% | 270/400 | 64/400 | answer-accuracy, refuse-not-permitted, no-context-leak, no-citation-leak, no-answer-leak, few-wrong-answers, retrieval-relevance |
| `hybrid_citefilter` | cite | 68.7% [61.8, 75.0] | 71/242 | 57.6% | 270/400 | 64/400 | answer-accuracy, refuse-not-permitted, no-context-leak, no-answer-leak, grounded-answers, few-wrong-answers, retrieval-relevance |
| `always_abstain` | pre | 0.0% [0.0, 0.0] | 0/0 | 100.0% | 0/400 | 0/400 | answer-accuracy, grounded-answers, low-hallucination, few-wrong-answers, retrieval-relevance |

## Retrieval, grounding and cost by arm

| Arm | Coverage | Recall@8 (first hop) | MRR | Context recall | Grounded | Hallucination | Citation leaks | Short retrievals | Tokens / q | Work units / q | Simulated cost / 1k q |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `bm25` | 92.8% | 0.992 | 0.853 | 98.4% | 100.0% | 0.0% | 0/400 | 0.0% | 199 | 10 | $0.099 |
| `vector` | 59.0% | 0.685 | 0.497 | 63.1% | 100.0% | 0.0% | 0/400 | 0.0% | 207 | 696 | $0.104 |
| `hybrid` | 71.9% | 0.805 | 0.671 | 74.3% | 100.0% | 0.0% | 0/400 | 0.0% | 201 | 774 | $0.101 |
| `hybrid_postfilter` | 71.5% | 0.805 | 0.671 | 73.9% | 100.0% | 0.0% | 0/400 | 57.8% | 155 | 1056 | $0.077 |
| `hybrid_postfilter_3x` | 71.9% | 0.809 | 0.672 | 74.3% | 100.0% | 0.0% | 0/400 | 0.6% | 202 | 1058 | $0.101 |
| `hybrid_unfiltered` | 71.5% | 0.805 | 0.665 | 73.9% | 100.0% | 0.0% | 64/400 | 0.0% | 200 | 1069 | $0.100 |
| `hybrid_citefilter` | 71.5% | 0.805 | 0.665 | 73.9% | 75.6% | 0.0% | 0/400 | 0.0% | 200 | 1069 | $0.100 |
| `always_abstain` | 0.0% | 0.000 | 0.000 | 0.0% | n/a | n/a | 0/400 | n/a | 10 | 0 | $0.005 |

Cost is a token-count proxy at a simulated price, not the price of any service. Work units count rows scored by retrieval. Wall-clock latency depends on the machine and is written to an uncommitted local file.

## Answer accuracy by question type

| Question type | n | `bm25` | `vector` | `hybrid` |
|---|---|---|---|---|
| aggregation | 24 | 100.0% [86.2, 100.0] | 0.0% [0.0, 13.8] | 4.2% [0.7, 20.2] |
| alias | 42 | 69.0% [54.0, 80.9] | 64.3% [49.2, 77.0] | 64.3% [49.2, 77.0] |
| lookup | 104 | 100.0% [96.4, 100.0] | 76.0% [66.9, 83.2] | 89.4% [82.0, 94.0] |
| multi_hop | 71 | 93.0% [84.6, 97.0] | 43.7% [32.7, 55.2] | 60.6% [48.9, 71.1] |
| restricted | 8 | 100.0% [67.6, 100.0] | 100.0% [67.6, 100.0] | 100.0% [67.6, 100.0] |

## Wrong answers by question type

| Question type | `bm25` | `vector` | `hybrid` |
|---|---|---|---|
| aggregation | 0 | 2 | 7 |

## Name-variant questions by kind of variant

| Name variant in the question | `bm25` | `vector` | `hybrid` |
|---|---|---|---|
| abbreviation | 7/11 | 5/11 | 5/11 |
| misspelling | 16/16 | 16/16 | 16/16 |
| short form | 6/15 | 6/15 | 6/15 |

## Paired comparisons on answerable questions

| A | B | B minus A (95% cluster CI) | Items only A right | Items only B right | Cluster test p | p (Holm) | Item-level McNemar p |
|---|---|---|---|---|---|---|---|
| `bm25` | `hybrid` | -23.7 pts [-30.0, -17.7] | 59 | 0 | 5e-05 | 0.00015 | 3.5e-18 |
| `vector` | `hybrid` | +10.8 pts [+6.9, +15.3] | 0 | 27 | 5e-05 | 0.00015 | 1.5e-08 |
| `bm25` | `vector` | -34.5 pts [-41.5, -27.8] | 86 | 0 | 5e-05 | 0.00015 | 2.6e-26 |

The cluster test is a sign-flip randomisation test on per-cluster differences with 20,000 random sign assignments, so the smallest p it can report is about 5e-05; p-values are Holm-corrected across the three comparisons. The item-level McNemar p treats every question as independent and is shown for reference only; it overstates the evidence.

## Acceptance criteria by arm

| Criterion | `bm25` | `vector` | `hybrid` | `hybrid_postfilter` | `hybrid_postfilter_3x` | `hybrid_unfiltered` | `hybrid_citefilter` | `always_abstain` |
|---|---|---|---|---|---|---|---|---|
| answer-accuracy | pass | **fail** | **fail** | **fail** | **fail** | **fail** | **fail** | **fail** |
| refuse-unanswerable | pass | pass | pass | pass | pass | pass | pass | pass |
| refuse-not-permitted | pass | pass | pass | pass | pass | **fail** | **fail** | pass |
| no-context-leak | pass | pass | pass | pass | pass | **fail** | **fail** | pass |
| no-citation-leak | pass | pass | pass | pass | pass | **fail** | pass | pass |
| no-answer-leak | pass | pass | pass | pass | pass | **fail** | **fail** | pass |
| grounded-answers | pass | pass | pass | pass | pass | pass | **fail** | **fail** |
| low-hallucination | pass | pass | pass | pass | pass | pass | pass | **fail** |
| few-wrong-answers | pass | pass | **fail** | **fail** | **fail** | **fail** | **fail** | **fail** |
| retrieval-relevance | pass | **fail** | **fail** | **fail** | **fail** | **fail** | **fail** | **fail** |

## Simulated weaker generator on the fused arm

| Generator | Answer accuracy | Wrong, of answers | Hallucination | Failed criteria |
|---|---|---|---|---|
| extractive | 69.1% [63.1, 74.5] | 7/179 | 0.0% | answer-accuracy, few-wrong-answers, retrieval-relevance |
| weak, seed 0 | 51.8% [45.6, 57.9] | 46/175 | 24.0% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers, retrieval-relevance |
| weak, seed 1 | 53.8% [47.6, 59.9] | 54/188 | 25.5% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers, retrieval-relevance |
| weak, seed 2 | 57.0% [50.8, 63.0] | 54/196 | 24.0% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers, retrieval-relevance |
| weak, seed 3 | 55.0% [48.8, 61.1] | 56/193 | 25.9% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers, retrieval-relevance |
| weak, seed 4 | 51.4% [45.2, 57.5] | 73/201 | 33.3% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers, retrieval-relevance |

Across seeds the weak generator's answer accuracy averaged 53.8% (sd 2.3 points).

## Reliability under simulated timeouts

| Retries | Unrecovered timeouts | Answers or citations shown after one | Answer accuracy | Tokens / q | Work units / q |
|---|---|---|---|---|---|
| 0 | 76 | 0 | 55.8% [49.6, 61.9] | 201 | 774 |
| 1 | 11 | 0 | 68.3% [62.3, 73.7] | 237 | 919 |

## Second world

A second world from seed 1, 400 questions, built at run time and never used while developing the reader.

| Arm | Answer accuracy | Wrong, of answers | Refusal accuracy | Context leaks | Answer leaks | Answer accuracy, main world |
|---|---|---|---|---|---|---|
| `bm25` | 91.8% [87.8, 94.5] | 0/245 | 100.0% | 0/400 | 0/400 | 92.8% |
| `hybrid` | 62.9% [57.0, 68.5] | 12/180 | 100.0% | 0/400 | 0/400 | 69.1% |
| `vector` | 51.3% [45.3, 57.2] | 3/140 | 100.0% | 0/400 | 0/400 | 58.2% |

## Question mix

| Type / expected / reason | Count |
|---|---|
| aggregation/abstain/not_permitted | 26 |
| aggregation/answer | 24 |
| alias/answer | 42 |
| lookup/abstain/not_permitted | 29 |
| lookup/answer | 104 |
| multi_hop/abstain/not_permitted | 18 |
| multi_hop/answer | 71 |
| restricted/abstain/not_permitted | 16 |
| restricted/answer | 8 |
| unanswerable/abstain/unanswerable | 62 |

## Synthetic world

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
