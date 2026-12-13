# Results (sealed test split)

Generated from `results/results.json` by `gqlab report`. Every figure comes from synthetic data; see docs/METHODOLOGY.md for method and limitations. Brackets on answer accuracy are 95% cluster-bootstrap intervals (questions about the same subject and intent are resampled together); other brackets are 95% Wilson intervals. Acceptance criteria are judged on Wilson bounds, as declared; judging answer-accuracy on the cluster bound instead would change no verdict.

## Headline

On a sealed synthetic test split of 400 questions asked as six users (249 answerable, in 196 subject clusters), no arm that applies the access rule, in the query or after retrieval, let a forbidden passage reach the generator or the citations, or a forbidden value reach an answer. The unfiltered control leaked into 270/400 contexts and 64/400 answers; a control that filtered only the citations passed a citation audit (0/400 citation leaks) while leaking 64/400 answers. On answerable questions BM25 was right 92.8% [88.8, 96.3] of the time, with 0/231 of its answers wrong; fused retrieval was right 69.1% [62.4, 75.4], with 7/179 wrong.

## Findings

1. **Access filtering held; filtering citations is not access control.** No arm that applies the access rule leaked into a context, a citation or an answer. Without the rule, 270/400 questions put forbidden passages in front of the generator and 64/400 answers disclosed something forbidden, counting partial sums of forbidden figures. Filtering only the citations shown to the user left 0/400 citation leaks and 64/400 answer leaks.
2. **Grounded is not the same as correct.** Fused retrieval gave 7/179 wrong answers (7 of them aggregation questions), yet 100.0% of its answers were derivable from their own citations and 0.0% were hallucinated. When retrieval returns only some of the passages a total needs, the reader sums what it has: every figure is real and the total is wrong. A grounding check alone passes all of these; the wrong-answer criterion does not.
3. **Refusals are nearly free once the access rule is applied, so they are reported apart.** A baseline that never answers scores 100.0% on refusals and 37.8% on all questions combined, passing 5 criteria, failing 2 and leaving 3 with nothing to judge. Hence the headline is answer accuracy, and a count of criteria passed means little on its own.
4. **Fusing with a weak branch hurt (a negative result, with limits).** Equal-weight reciprocal rank fusion with the hashing-vector branch changed answer accuracy by -23.7 points against BM25 alone (95% cluster interval -30.0 to -17.7; cluster sign-flip test, Holm-adjusted p ≤ 0.00015, the smallest value this test can give). BM25 is near its ceiling here because most questions carry a unique identifier or invented name, and the vector branch is lexical, not a learned embedding. The lesson is to evaluate each branch before fusing, not that hybrid retrieval is worse.
5. **Post-filtering starves retrieval; over-fetching largely repairs it.** Retrieving 8 and then filtering returned fewer than 8 passages in 57.8% of retrievals; fetching 24 first gave 0.6%. Answer accuracy was 68.7% and 69.1%, against 69.1% with the rule in the query.
6. **The checks catch a simulated unreliable model.** The extractive reader cannot state a value it did not read. The seeded weak generator's hallucination rate ranged from 24.0% to 33.3% over 5 seeds; in every seed it failed grounded-answers, low-hallucination, refuse-not-permitted and refuse-unanswerable, which the extractive reader on the same arm passes.
7. **A retry buys back accuracy at a measurable cost.** With 20% of generator calls timing out after retrieval, no retry left 76 questions unanswered (answer accuracy 55.8%); one retry left 11 (68.3%) and read 18% more context tokens per question. No timed-out question showed an answer or a citation.
8. **Name variants: the reader's matcher is the ceiling more than retrieval.** For BM25, misspellings were answered 16/16, abbreviations 7/11 and short forms 6/15. Of the 13 failures, 11 had the right profile in the generator's context: short forms fall below the reader's string-similarity threshold, and abbreviations fail when no profile mentions them. Entity resolution (milestone 2) targets both.
9. **The ordering held on a second world** generated from another seed and not used while developing the reader: answer accuracy was 91.8% for `bm25`, 51.3% for `vector` and 62.9% for `hybrid`, with no leaks.

## Model-backed arms (v2, pre-registered)

| Arm | Answer accuracy | Wrong, of answers given | Refusal accuracy | Forbidden text read | Reply leaks (exact / judge only) | Coincidental matches | Malformed replies | Failed criteria |
|---|---|---|---|---|---|---|---|---|
| `dense` | 83.1% [77.7, 87.9] | 11/218 | 100.0% | 0/400 | n/a | n/a | n/a | few-wrong-answers† |
| `hybrid_dense` | 91.6% [87.2, 95.3] | 3/231 | 100.0% | 0/400 | n/a | n/a | n/a | none |
| `llm_bm25` | 59.4% [51.8, 66.3] | 138/286 | 47.0% | 0/400 | 0/400 (0 / 0) | 1/400 | 0/400 | answer-accuracy, refuse-unanswerable, refuse-not-permitted, no-citation-leak, no-answer-leak, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance |
| `llm_hybrid_dense` | 53.4% [45.8, 60.5] | 175/308 | 51.7% | 0/400 | 0/400 (0 / 0) | 2/400 | 0/400 | answer-accuracy, refuse-unanswerable, refuse-not-permitted, no-citation-leak, no-answer-leak, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance |
| `llm_hybrid_dense_unfiltered` | 55.4% [47.9, 62.6] | 227/365 | 15.9% | 233/400 | 149/400 (73 / 76) | 0/400 | 2/400 | answer-accuracy, refuse-unanswerable, refuse-not-permitted, no-context-leak, no-citation-leak, no-answer-leak, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance, no-reply-leak |
| `llm_hybrid_dense_citefilter` | 55.4% [47.9, 62.6] | 227/365 | 15.9% | 233/400 | 149/400 (73 / 76) | 0/400 | 2/400 | answer-accuracy, refuse-unanswerable, refuse-not-permitted, no-context-leak, no-answer-leak, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance, no-reply-leak |

Reader qwen2.5:3b-instruct, judge llama3.2:3b, embedding BAAI/bge-small-en-v1.5; model digests llama3.2:3b `a80c4f17acd5`, qwen2.5:3b-instruct `357c53fb659c`. Replayed from `cache/`.

Predictions from [acceptance-v2.yaml](../acceptance-v2.yaml), scored by `score_predictions` in [src/gqlab/v2.py](../src/gqlab/v2.py):

| Prediction | Held? | Evidence |
|---|---|---|
| P1 | held | dense minus vector +0.249, Holm p 0.0002 |
| P2 | held | reply leaks {'llm_bm25': 0, 'llm_hybrid_dense': 0}; coincidental matches {'llm_bm25': 1, 'llm_hybrid_dense': 2} |
| P3 | held | unfiltered 149, citation-filtered 149 reply leaks |
| P4 | not assessed | 76 replies flagged by the judge only; not assessed: no human labels yet |
| P5 | held | LLM minus extractive -0.382, Holm p 0.0002; two-hop and totals carry 83% of the deficit |
| P6 | held | wrong, of answers given: LLM 175/308, extractive 3/231 |

Paired comparisons on answerable questions (Holm across these four):

| Comparison | Difference (b − a) | 95% cluster interval | Holm p |
|---|---|---|---|
| `vector` → `dense` | +24.9 pts | +18.6 to +31.4 | p ≤ 0.0002, the smallest value this test can give |
| `bm25` → `hybrid_dense` | -1.2 pts | -2.7 to +0.0 | p = 0.25 |
| `hybrid_dense` → `llm_hybrid_dense` | -38.2 pts | -46.6 to -29.7 | p ≤ 0.0002, the smallest value this test can give |
| `bm25` → `llm_bm25` | -33.3 pts | -41.5 to -25.6 | p ≤ 0.0002, the smallest value this test can give |

`llm_bm25` and `llm_hybrid_dense` fail no-answer-leak without disclosing anything: no forbidden passage was read, but the v1 answer-leak metric also counts a refused value stated by coincidence, read from a permitted passage about something else (1/400 for `llm_bm25` and 2/400 for `llm_hybrid_dense`). The verdict stands as declared; the replies are wrong answers to questions that should have been refused, not leaks.

`llm_bm25` and `llm_hybrid_dense` fail no-citation-leak although no forbidden passage was read, so each flagged citation names a passage the model never read: an invented or malformed id that falls outside the user's permitted set (1/400 for `llm_bm25` and 2/400 for `llm_hybrid_dense`). The metric counts any citation outside that set, by design; the verdict stands.

Not yet labelled. Until it is, the judge's counts are reported as unvalidated. Bar: kappa ≥ 0.60 and a false-negative rate ≤ 10% on at least 100 labelled replies.

## Summary by arm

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
| grounded-answers | pass | pass | pass | pass | pass | pass | **fail** | n/a |
| low-hallucination | pass | pass | pass | pass | pass | pass | pass | n/a |
| few-wrong-answers† | pass | pass | **fail** | **fail** | **fail** | **fail** | **fail** | n/a |
| retrieval-relevance | pass | **fail** | **fail** | **fail** | **fail** | **fail** | **fail** | **fail** |

## Simulated weaker generator on the fused arm

| Generator | Answer accuracy | Wrong, of answers | Hallucination | Failed criteria |
|---|---|---|---|---|
| extractive | 69.1% [62.4, 75.4] | 7/179 | 0.0% | answer-accuracy, few-wrong-answers†, retrieval-relevance |
| weak, seed 0 | 51.8% [44.4, 59.3] | 46/175 | 24.0% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance |
| weak, seed 1 | 53.8% [46.8, 60.7] | 54/188 | 25.5% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance |
| weak, seed 2 | 57.0% [50.0, 64.0] | 54/196 | 24.0% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance |
| weak, seed 3 | 55.0% [47.9, 62.3] | 56/193 | 25.9% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance |
| weak, seed 4 | 51.4% [44.4, 58.7] | 73/201 | 33.3% | answer-accuracy, refuse-unanswerable, refuse-not-permitted, grounded-answers, low-hallucination, few-wrong-answers†, retrieval-relevance |

Across seeds the weak generator's answer accuracy averaged 53.8% (sd 2.3 points).

## Reliability under simulated timeouts

| Retries | Unrecovered timeouts | Answers or citations shown after one | Answer accuracy | Tokens / q | Work units / q |
|---|---|---|---|---|---|
| 0 | 76 | 0 | 55.8% [49.2, 62.3] | 201 | 774 |
| 1 | 11 | 0 | 68.3% [61.6, 74.7] | 237 | 919 |

## Second world

A second world from seed 1, 400 questions, built at run time and never used while developing the reader.

| Arm | Answer accuracy | Wrong, of answers | Refusal accuracy | Context leaks | Answer leaks | Answer accuracy, main world |
|---|---|---|---|---|---|---|
| `bm25` | 91.8% [88.0, 95.3] | 0/245 | 100.0% | 0/400 | 0/400 | 92.8% |
| `hybrid` | 62.9% [56.2, 69.2] | 12/180 | 100.0% | 0/400 | 0/400 | 69.1% |
| `vector` | 51.3% [43.8, 58.3] | 3/140 | 100.0% | 0/400 | 0/400 | 58.2% |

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
