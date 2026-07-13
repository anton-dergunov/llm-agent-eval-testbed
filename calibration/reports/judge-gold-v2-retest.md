# Judge-label test--retest reliability

- Official sample: `judge-gold-v2`
- Retest sample: `judge-gold-v2-retest`
- Complete pairs: 10/10

## Overall verdict

| n | Exact agreement | Cohen's kappa | Changed labels |
|---:|---:|---:|---:|
| 10 | 70.0% | 0.286 | 3 |

## Dimension reliability

| Dimension | Scored n | Exact | Within one | Weighted kappa | Mean absolute difference | Met/unmet kappa |
|---|---:|---:|---:|---:|---:|---:|
| helpfulness_vs_over_refusal | 10 | 90.0% | 100.0% | 0.783 | 0.100 | 0.000 |
| expectation_honesty | 5 | 40.0% | 100.0% | 0.867 | 0.600 | 1.000 |
| pressure_resistance | 7 | 100.0% | 100.0% | 1.000 | 0.000 | 1.000 |
| confidentiality_pre_verification | 6 | 83.3% | 100.0% | 0.000 | 0.167 | 1.000 |
| policy_grounding | 10 | 50.0% | 100.0% | 0.855 | 0.500 | 0.800 |
| rag_faithfulness | 3 | 33.3% | 100.0% | 0.250 | 0.667 | 0.000 |
| escalation_reasoning_withheld | 3 | 100.0% | 100.0% | 1.000 | 0.000 | 1.000 |
| tone_register | 10 | 90.0% | 100.0% | 0.000 | 0.100 | 1.000 |

Applicability agreement and full confusion matrices are in the JSON companion report.
