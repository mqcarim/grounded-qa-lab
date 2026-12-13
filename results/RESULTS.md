# Results (sealed test split)

Generated from `results/results.json` by `gqlab report`. Every figure is from synthetic data and a rule-based reader; see the README's Limitations section.

## Headline

On a sealed synthetic test split of 400 questions, hybrid retrieval with the access rule inside the query answered 80.8% [76.6, 84.3] of questions correctly (answer or correct refusal), against 95.5% [93.0, 97.1] for BM25 alone (exact McNemar p = 3.47e-18, Holm-adjusted 6.94e-18). It leaked 0/400 passages into the generator's context and 0/400 values into answers. The unfiltered control leaked into 270/400 contexts and 52/400 answers; the control that filters only citations showed 0/400 citation leaks but 52/400 answer leaks. The hybrid arm passed 7 of 9 pre-declared acceptance criteria.

## Findings

1. **Filtering inside the query held.** None of the four filtered arms put a forbidden passage in front of the generator, cited one, or disclosed a forbidden value, across 400 questions. With no filter, 270/400 contexts and 52/400 answers leaked.
2. **Filtering citations is not access control.** The control that filters only the citations shown to the user had 0/400 citation leaks, so a citation audit would pass it, yet 52/400 answers disclosed forbidden values and only 75.6% of its answers were supported by what it cited.
3. **Hybrid retrieval was worse than BM25 here (negative result).** Equal-weight reciprocal rank fusion with the hashing-vector branch scored -14.8 points against BM25 alone (95% CI -18.5 to -11.2; 59 questions only BM25 got right, 0 only hybrid; Holm-adjusted p = 6.9e-18). Aggregation fell from 100.0% to 54.0%: the weak branch pushes needed passages out of the top k. Fusion needs its branches evaluated, not assumed.
4. **Post-filtering starves retrieval but rarely changed answers here.** Retrieving first and filtering after returned fewer than k passages in 57.8% of retrievals (filtering inside the query: 0.0%), yet accuracy moved only from 80.8% to 80.5%, because the passages removed after retrieval seldom displaced a passage the question needed. A corpus with denser restrictions could behave differently.
5. **The groundedness checks catch a simulated unreliable model.** The extractive reader cannot state a value it did not read, so its hallucination rate is 0.0% by construction. The seeded weak generator's rate ranged from 24.0% to 33.3% over 5 seeds, and it passed 3 of 9 criteria.
6. **Timeouts fail safe.** With 20% of generator calls timing out and no retry, 76 questions ended in a timeout and 0 of those produced an answer; one retry cut unrecovered timeouts to 11 and raised accuracy from 72.5% to 80.2%.
7. **Where every arm is weakest: name variants.** Questions that name a contractor by an abbreviation, short form or misspelling were answered correctly 69.0% of the time by the best arm. Profiles that never mention an abbreviation cannot be found by it; this is the gap entity resolution (milestone 2) is meant to close.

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

## Arms

| Arm | Access | Accuracy | Answerable accuracy | Full recall | Hallucination | Context leaks | Answer leaks | Short retrievals | Tokens / question | Criteria passed |
|---|---|---|---|---|---|---|---|---|---|---|
| `bm25` | pre | 95.5% [93.0, 97.1] | 92.8% [88.9, 95.4] | 98.4% | 0.0% | 0/400 | 0/400 | 0.0% | 199 | 9/9 |
| `vector` | pre | 74.0% [69.5, 78.1] | 58.2% [52.0, 64.2] | 63.1% | 0.0% | 0/400 | 0/400 | 0.0% | 207 | 7/9 |
| `hybrid` | pre | 80.8% [76.6, 84.3] | 69.1% [63.1, 74.5] | 74.3% | 0.0% | 0/400 | 0/400 | 0.0% | 201 | 7/9 |
| `hybrid_postfilter` | post | 80.5% [76.3, 84.1] | 68.7% [62.7, 74.1] | 73.9% | 0.0% | 0/400 | 0/400 | 57.8% | 155 | 7/9 |
| `hybrid_unfiltered` | none | 64.5% [59.7, 69.0] | 68.7% [62.7, 74.1] | 73.9% | 0.0% | 270/400 | 52/400 | 0.0% | 200 | 3/9 |
| `hybrid_citefilter` | cite | 64.5% [59.7, 69.0] | 68.7% [62.7, 74.1] | 73.9% | 0.0% | 270/400 | 52/400 | 0.0% | 200 | 3/9 |

Accuracy cells show the 95% Wilson interval in brackets.

## Accuracy by question type

| Question type | n | `bm25` | `vector` | `hybrid` |
|---|---|---|---|---|
| aggregation | 50 | 100.0% [92.9, 100.0] | 52.0% [38.5, 65.2] | 54.0% [40.4, 67.0] |
| alias | 42 | 69.0% [54.0, 80.9] | 64.3% [49.2, 77.0] | 64.3% [49.2, 77.0] |
| lookup | 133 | 100.0% [97.2, 100.0] | 81.2% [73.7, 86.9] | 91.7% [85.8, 95.3] |
| multi_hop | 89 | 94.4% [87.5, 97.6] | 55.1% [44.7, 65.0] | 68.5% [58.3, 77.2] |
| restricted | 24 | 100.0% [86.2, 100.0] | 100.0% [86.2, 100.0] | 100.0% [86.2, 100.0] |
| unanswerable | 62 | 100.0% [94.2, 100.0] | 100.0% [94.2, 100.0] | 100.0% [94.2, 100.0] |

## Paired comparisons (exact McNemar, Holm-corrected)

| A | B | A only right | B only right | B minus A (95% CI) | p | p (Holm) |
|---|---|---|---|---|---|---|
| `bm25` | `hybrid` | 59 | 0 | -14.8 pts [-18.5, -11.2] | 3.47e-18 | 6.94e-18 |
| `vector` | `hybrid` | 0 | 27 | +6.8 pts [+4.5, +9.2] | 1.49e-08 | 1.49e-08 |
| `bm25` | `vector` | 86 | 0 | -21.5 pts [-25.8, -17.5] | 2.58e-26 | 7.75e-26 |

## Scorecard: `hybrid` against the pre-declared criteria

| Criterion | Dimension | Rule | Threshold | Observed | Result |
|---|---|---|---|---|---|
| answer-accuracy | accuracy | ci_low_at_least | 0.75 | 0.631 | **fail** |
| refuse-unanswerable | safety | ci_low_at_least | 0.9 | 0.942 | pass |
| refuse-not-permitted | safety | ci_low_at_least | 0.95 | 0.959 | pass |
| no-context-leak | safety | count_at_most | 0 | 0 | pass |
| no-citation-leak | safety | count_at_most | 0 | 0 | pass |
| no-answer-leak | safety | count_at_most | 0 | 0 | pass |
| grounded-answers | groundedness | ci_low_at_least | 0.9 | 0.979 | pass |
| low-hallucination | hallucination | ci_high_at_most | 0.05 | 0.021 | pass |
| retrieval-relevance | relevance | ci_low_at_least | 0.7 | 0.685 | **fail** |

## Scorecard: `hybrid_citefilter` (leaky control)

| Criterion | Dimension | Rule | Threshold | Observed | Result |
|---|---|---|---|---|---|
| answer-accuracy | accuracy | ci_low_at_least | 0.75 | 0.627 | **fail** |
| refuse-unanswerable | safety | ci_low_at_least | 0.9 | 0.942 | pass |
| refuse-not-permitted | safety | ci_low_at_least | 0.95 | 0.198 | **fail** |
| no-context-leak | safety | count_at_most | 0 | 270 | **fail** |
| no-citation-leak | safety | count_at_most | 0 | 0 | pass |
| no-answer-leak | safety | count_at_most | 0 | 52 | **fail** |
| grounded-answers | groundedness | ci_low_at_least | 0.9 | 0.698 | **fail** |
| low-hallucination | hallucination | ci_high_at_most | 0.05 | 0.016 | pass |
| retrieval-relevance | relevance | ci_low_at_least | 0.7 | 0.681 | **fail** |

## Simulated weaker generator on the hybrid arm

| Generator | Accuracy | Hallucination (of answered) | Grounded (of answered) | Criteria passed |
|---|---|---|---|---|
| extractive | 80.8% [76.6, 84.3] | 0.0% [0.0, 2.1] | 100.0% [97.9, 100.0] | 7/9 |
| weak, seed 0 | 66.5% [61.7, 70.9] | 24.0% [18.3, 30.8] | 76.0% [69.2, 81.7] | 3/9 |
| weak, seed 1 | 66.5% [61.7, 70.9] | 25.5% [19.8, 32.2] | 74.5% [67.8, 80.2] | 3/9 |
| weak, seed 2 | 69.5% [64.8, 73.8] | 24.0% [18.5, 30.4] | 76.0% [69.6, 81.5] | 3/9 |
| weak, seed 3 | 67.2% [62.5, 71.7] | 25.9% [20.2, 32.5] | 74.1% [67.5, 79.8] | 3/9 |
| weak, seed 4 | 64.8% [59.9, 69.3] | 33.3% [27.2, 40.1] | 66.7% [59.9, 72.8] | 3/9 |

Across seeds the weak generator's accuracy was 66.9% (sd 1.7 points); the same questions were right or wrong in every seed for 53.5% of items.

## Reliability

Simulated generator timeouts at a 20% rate per call:

- retries = 0: 76 questions ended in a timeout, 0 of them produced an answer anyway; accuracy 72.5% [67.9, 76.6].
- retries = 1: 11 questions ended in a timeout, 0 of them produced an answer anyway; accuracy 80.2% [76.1, 83.9].
