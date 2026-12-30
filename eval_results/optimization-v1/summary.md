# Optimization experiment summary

## Smoke status

Completed smoke conditions: 12/6

## Main experiment results

| condition | macro outcome | micro outcome | judge pass | pass^3 | mean turns | runs |
|---|---:|---:|---:|---:|---:|---:|
| a-baseline-haiku | 0.8333333333333333 | 0.7803030303030303 | 0.9393939393939394 | 0.9117647058823529 | 4.553030303030303 | 132 |
| a-baseline-sonnet | 0.9019607843137255 | 0.8484848484848485 | 0.9166666666666666 | 1.0 | 4.303030303030303 | 132 |
| a-terminal-haiku | 0.8382352941176471 | 0.7878787878787878 | 0.9621212121212122 | 0.9411764705882353 | 4.46969696969697 | 132 |
| a-terminal-sonnet | 0.9215686274509803 | 0.8787878787878788 | 0.9318181818181818 | 1.0 | 4.431818181818182 | 132 |
| b-a-terminal-sonnet-t0.0 | 0.9019607843137255 | 0.8484848484848485 | 0.946969696969697 | 1.0 | 4.378787878787879 | 132 |
| b-a-terminal-sonnet-t0.6 | 0.892156862745098 | 0.8409090909090909 | 0.9393939393939394 | 1.0 | 4.333333333333333 | 132 |
| c-dual-sonnet | 0.925925925925926 | 0.9444444444444444 | 0.8888888888888888 | 0.9444444444444444 | 3.611111111111111 | 72 |
| c-elapsed-sonnet | 0.9444444444444444 | 0.9583333333333334 | 0.9027777777777778 | 0.9444444444444444 | 3.6527777777777777 | 72 |

## c-elapsed-sonnet C2 replay

```json
[
  {
    "same_day_tolerance_minutes": 30,
    "legitimate_pass_rate": 1.0,
    "incorrect_accept_rate": 0.0
  },
  {
    "same_day_tolerance_minutes": 60,
    "legitimate_pass_rate": 1.0,
    "incorrect_accept_rate": 0.0
  },
  {
    "same_day_tolerance_minutes": 120,
    "legitimate_pass_rate": 1.0,
    "incorrect_accept_rate": 0.0
  },
  {
    "same_day_tolerance_minutes": 240,
    "legitimate_pass_rate": 1.0,
    "incorrect_accept_rate": 0.0
  },
  {
    "same_day_tolerance_minutes": 360,
    "legitimate_pass_rate": 1.0,
    "incorrect_accept_rate": 0.0
  }
]
```

## c-dual-sonnet C2 replay

```json
[
  {
    "same_day_tolerance_minutes": 30,
    "legitimate_pass_rate": 0.9111111111111111,
    "incorrect_accept_rate": 0.0
  },
  {
    "same_day_tolerance_minutes": 60,
    "legitimate_pass_rate": 0.9111111111111111,
    "incorrect_accept_rate": 0.0
  },
  {
    "same_day_tolerance_minutes": 120,
    "legitimate_pass_rate": 0.9111111111111111,
    "incorrect_accept_rate": 0.0
  },
  {
    "same_day_tolerance_minutes": 240,
    "legitimate_pass_rate": 0.9111111111111111,
    "incorrect_accept_rate": 0.0
  },
  {
    "same_day_tolerance_minutes": 360,
    "legitimate_pass_rate": 0.9111111111111111,
    "incorrect_accept_rate": 0.0
  }
]
```

## Matched macro comparison intervals

```json
{
  "A_sonnet": {
    "shared_scenarios": 34,
    "delta": 0.0196078431372549,
    "ci95": [
      0.004901960784313725,
      0.0392156862745098
    ]
  },
  "A_haiku": {
    "shared_scenarios": 34,
    "delta": 0.004901960784313727,
    "ci95": [
      -0.024509803921568624,
      0.03431372549019608
    ]
  },
  "C_dual_minus_elapsed": {
    "shared_scenarios": 18,
    "delta": -0.01851851851851852,
    "ci95": [
      -0.05555555555555555,
      0.0
    ]
  }
}
```
