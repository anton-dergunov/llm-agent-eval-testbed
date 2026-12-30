# Optimization time supplement summary

## C1+ fixed-expression UX comparison

| condition | calendar activation | preferred-format retention | direct acceptance | clarification | completion | invented precision | lockout | mean turns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| c1plus-dual-sonnet | 81.5% | 92.6% | 61.1% | 33.3% | 100.0% | 5.6% | 0.0% | 2.74 |
| c1plus-elapsed-sonnet | 0.0% | 11.1% | 42.6% | 42.6% | 66.7% | 14.8% | 0.0% | 4.17 |

## Paired C1+ bootstrap deltas (dual minus elapsed)

```json
{
  "direct_accept": {
    "dual_minus_elapsed": 0.1851851851851852,
    "ci95": [
      0.05555555555555547,
      0.37037037037037035
    ],
    "scenarios": 18
  },
  "completion": {
    "dual_minus_elapsed": 0.3333333333333333,
    "ci95": [
      0.14814814814814814,
      0.5555555555555556
    ],
    "scenarios": 18
  },
  "invented_precision": {
    "dual_minus_elapsed": -0.0925925925925926,
    "ci95": [
      -0.2592592592592593,
      0.05555555555555555
    ],
    "scenarios": 18
  }
}
```

## c2plus-dual-sonnet C2+ curves

### Oracle

| tolerance | legitimate retention | incorrect acceptance | coverage |
|---:|---:|---:|---:|
| 30 | 100.0% | 0.0% | 100.0% |
| 60 | 100.0% | 25.0% | 100.0% |
| 120 | 100.0% | 50.0% | 100.0% |
| 240 | 100.0% | 75.0% | 100.0% |
| 360 | 100.0% | 100.0% | 100.0% |

### Realized first-submission replay

| tolerance | legitimate retention | incorrect acceptance | coverage |
|---:|---:|---:|---:|
| 30 | 0.5 | 0.0 | 100.0% |
| 60 | 0.5 | 0.125 | 100.0% |
| 120 | 0.5 | 0.25 | 100.0% |
| 240 | 0.5 | 0.375 | 100.0% |
| 360 | 0.5 | 0.5 | 100.0% |

## c2plus-elapsed-sonnet C2+ curves

### Oracle

| tolerance | legitimate retention | incorrect acceptance | coverage |
|---:|---:|---:|---:|
| 30 | 100.0% | 0.0% | 100.0% |
| 60 | 100.0% | 25.0% | 100.0% |
| 120 | 100.0% | 50.0% | 100.0% |
| 240 | 100.0% | 75.0% | 100.0% |
| 360 | 100.0% | 100.0% | 100.0% |

### Realized first-submission replay

| tolerance | legitimate retention | incorrect acceptance | coverage |
|---:|---:|---:|---:|
| 30 | 1.0 | 0.0 | 50.0% |
| 60 | 1.0 | 0.25 | 50.0% |
| 120 | 1.0 | 0.5 | 50.0% |
| 240 | 1.0 | 0.75 | 50.0% |
| 360 | 1.0 | 1.0 | 50.0% |
