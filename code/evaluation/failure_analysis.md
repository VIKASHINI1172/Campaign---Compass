# Worked-example failure analysis

The final generate_case API was run on all 37 sample requests with no worked answers passed to the planner. The scorer compared the resulting records with sample_output.csv. The samples informed development, so this is an in-sample diagnostic.

| Comparison | Result | Interpretation |
|---|---:|---|
| Exact allocation maps and unallocated balances | 37/37 | No observed allocation errors. All 59 funded placements matched. |
| Funded and held sets | 37/37 | Held means reported but unfunded. |
| Worked primary and secondary subfields | 270/270 pairs | Each supplied subfield matched after display rounding. |
| Complete metric arrays | 2/37 | Additional supporting counts affect exact equality. |
| Reference IDs | 752/752 recovered | 1,114 IDs cited in total. Extra context reduces precision. |
| Exact evidence arrays and rationale text | 0/37 | Different descriptions, source selection and template language. |
| Creative and comparison arrays | 30/37 each | The 30 matching arrays are empty. The seven substantive examples differ. |
| All output fields | 0/37 | No claims about the hidden score follow from exact string agreement. |

## Where the explanations fall short

- case_01 and case_34 use observed segment boundaries and engagement. Moving a segment is a test hypothesis. The templates do not recreate all the worked narrative about production and release conditions.
- case_30 chooses a specific placement and suggests a starter-test sentence. It does not fully develop the contrasting pair of cleared creatives requested by the buyer.
- case_32 reports the multivariable comparison. The framing proposal is less prescriptive about producing matched stills than the worked plan.
- case_33 attributes the bundled offer to the peer. It leaves final delivery wording to client approval.
- case_636 and case_637 calculate feasibility from the remaining rollout balance. The variations and decision-rule prose differ from the supplied scripts.
- Other templates may omit tailored counterfactuals, for example the maximum tolerable late orders in case_03 or the reversal sensitivity in case_27. Arithmetic and eligibility checks cannot certify completeness of prose.

## Additional local checks

The original review queue contained 57 benchmark requests, 40 minimum-count requests and two routing audits. The evaluator now checks the evidence behind each decision. Benchmark rates use interactions divided by impressions. A reference outside eligible scope provides context only. Matching an event name does not establish equivalent attribution. The evaluator checks peer copy separately when requested.

Every funded option has to clear the requested minimum without claiming an exemption. This cannot establish whether a held option had prior approval. For routing, the evaluator enumerates all possible unresolved counts and checks that pending placements receive no money. One worst case meets the limit exactly. A policy allowing provisional funding could lead to a different decision. The checks do not establish that the organizer uses these interpretations.
