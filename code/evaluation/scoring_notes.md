# Campaign Compass sample checks

Run from the checkout with Python 3.10 or later. Only the standard library is required.

- Run `python3 code/evaluation/score_samples.py --self-check` to check the reference plans.
- Run `python3 code/evaluation/score_samples.py` for a generated sample_predictions.csv in the repository root, or pass a CSV path as the argument. Use the 37 sample IDs, including case_636 and case_637. A missing file fails explicitly.
- Run `python3 code/evaluation/test_score_samples.py` for regression tests.

## Published criteria

The problem statement asks evaluators to assess evidence at the cutoff, reasoning from the correct records, and a decision that respects the request. The JSON guide specifies five arrays, measured zero versus missing values, distinct historical and forecast statuses, and comparison requirements. There are no published weights or official matching tolerances.

## Evidence from the worked plans

The 37 plans contain 59 funded placements, 270 metric entries, 752 references, two analyzed comparisons and seven proposed tests. Of the 270 secondary results, 110 pass, 96 fail and 64 are pending. Passing alone does not imply funding.

- case_01 rejects the cheaper failing Boston variant. case_11 applies a minimum rather than a maximum. case_25 accepts equality.
- case_12 distinguishes value per dollar from total value. case_13 leaves the whole budget unallocated.
- case_16 shares a market cap across ads. case_17 shows a zero placement cap. case_26 funds multiple placements.
- case_32 limits attribution when multiple elements changed. case_34 uses engagement to propose a test. case_636 and case_637 compare test cost with money left after rollout.

## Reading the diagnostics

The identifier aligns rows. Each row reports structure, exact decimal budget balance, constraint checks, funded and held set agreement, citation overlap and differing columns. The last line counts distinct source IDs per case. The scorer ignores top-level array order and JSON key order. Nested arrays keep their order. Wording differences are literal diagnostics. Exit 0 means all expected rows passed local checks, 1 means validation failures, 2 means file or header error. Reference self-comparison measures no predictive accuracy.

Local conventions, not verified judge rules: a held placement is a metric entry without funding. An omitted placement is unknown. Each placement has one allocation and one metric entry at most. A funded placement must have a cited positive qualifying outcome and a cited passing secondary report on a common delivery. Additional valid citations may lower agreement. No aggregate grade or invented weights are used.

Checks use source availability, request fields, confirmed statuses, raw secondary counts, eligible scopes, combined scope spend, ad dollar caps, exhausted capacity, analyzed arm IDs and reported test budget arithmetic. The scorer does not resolve conflicting snapshots, pool cohorts, convert positive unit capacity to dollars, independently recompute all primary values, or verify prose, creative details, test prices or deadlines. It cannot establish optimality. These remain separate from sample agreement.
