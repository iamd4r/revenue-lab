# Revenue Lab results

Simulated data, planted ground truth. Regenerate with `python -m lab generate && python -m lab report`.

Seed 7: 3,000 accounts, 7,809 contacts, 32,361 touches, 351 opportunities, 5,833 sequence enrolments.

## Attribution vs planted incremental effect

Credit share per channel. Error is the mean absolute error of share against the true incremental share, in percentage points (lower is better).

| Method | email | cold_call | linkedin | event | paid_ad | referral | Error (pp) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Truth** | 48.2% | 8.8% | 6.4% | 15.0% | 3.9% | 17.7% | 0.0 |
| Incremental, stratified by fit tier | 35.7% | 0.7% | 20.9% | 11.1% | 17.2% | 14.4% | 9.3 |
| Linear | 59.5% | 15.3% | 11.0% | 1.9% | 11.1% | 1.2% | 9.9 |
| Exposed vs unexposed (no adjustment) | 30.8% | 22.3% | 22.5% | 8.2% | 8.0% | 8.3% | 11.2 |
| Time decay (7-day half-life) | 39.2% | 22.0% | 17.9% | 2.0% | 16.7% | 2.3% | 12.5 |
| Position based (40/20/40) | 36.6% | 23.0% | 17.1% | 2.8% | 18.8% | 1.6% | 13.3 |
| Last touch | 32.5% | 23.9% | 19.8% | 2.4% | 19.5% | 2.1% | 14.7 |
| First touch | 26.8% | 26.6% | 18.3% | 3.8% | 23.0% | 1.5% | 16.2 |

Incremental opportunities per channel (stratified by fit tier, 95% bootstrap CI) vs truth:

| Channel | Estimate | 95% CI | Truth |
| --- | ---: | ---: | ---: |
| email | 50.7 | -11.2 to 107.2 | 72.5 |
| cold_call | 1.0 | -43.9 to 46.2 | 13.2 |
| linkedin | 29.7 | -1.0 to 60.4 | 9.6 |
| event | 15.7 | 3.7 to 28.7 | 22.5 |
| paid_ad | 24.5 | -3.4 to 52.9 | 5.9 |
| referral | 20.4 | 10.4 to 31.9 | 26.6 |

Truth inside the 95% CI for 6 of 6 channels.

Across seeds 1 to 20 (fresh datasets, no bootstrap), mean error in pp: Incremental, stratified by fit tier 6.6, Linear 9.3, Exposed vs unexposed (no adjustment) 9.7, Time decay (7-day half-life) 12.6, Position based (40/20/40) 12.7, Last touch 14.8, First touch 14.9. The incremental estimate beat every rule-based method on 19 of 20 seeds.

## Email sequence A/B test

| Arm | Contacts | Replies | Reply rate |
| --- | ---: | ---: | ---: |
| A | 2,846 | 175 | 6.15% |
| B | 2,987 | 246 | 8.24% |

Lift B - A: +2.09 pp (95% CI +0.76 to +3.41), z = 3.08, p = 0.0021. Planted lift: +2.00 pp, inside the CI. Sample ratio check p = 0.065.

Plan: 2,554 contacts per arm to detect 2.0 pp on a 6% baseline (alpha 0.05, power 0.80). Smallest arm: 2,846.

A/A simulation (2,000 tests, 138 days): false-positive rate 5.6% looking once, 25.1% peeking weekly, 40.8% peeking daily.

## Lead score (held-out accounts)

Split: 2,100 train / 900 test accounts (106 test positives, base rate 11.8%).

| Model | AUC | Top-decile rate | Top-decile lift |
| --- | ---: | ---: | ---: |
| Logistic regression (firmographics + channel flags) | 0.697 | 25.6% | 2.17x |
| Logistic regression (firmographics only) | 0.665 | 23.3% | 1.98x |
| Rules: fit tier A=3, B=2, C=1 | 0.645 | 23.1% | 1.96x |
| Planted model (ceiling, not learnable in practice) | 0.717 | 32.2% | 2.74x |

| Coefficient | Planted | Learned | 95% CI |
| --- | ---: | ---: | ---: |
| intercept | -3.00 | -2.77 | -3.15 to -2.40 |
| log_employees | 0.55 | 0.70 | 0.54 to 0.85 |
| target_industry | 0.70 | 0.41 | 0.12 to 0.70 |
| email | 0.35 | 0.20 | -0.15 to 0.55 |
| cold_call | 0.10 | -0.07 | -0.37 to 0.24 |
| linkedin | 0.08 | 0.21 | -0.08 to 0.50 |
| event | 0.70 | 0.53 | 0.11 to 0.94 |
| paid_ad | 0.05 | 0.19 | -0.09 to 0.47 |
| referral | 1.40 | 0.83 | 0.29 to 1.38 (planted outside CI) |

## Illustrative estimate (not measured)

Assumes a $500,000 budget split in proportion to credit: Incremental, stratified by fit tier misplaces $139,000, Linear misplaces $148,000, Exposed vs unexposed (no adjustment) misplaces $168,000, Time decay (7-day half-life) misplaces $187,000, Position based (40/20/40) misplaces $199,000, Last touch misplaces $220,000, First touch misplaces $244,000.

With 12 A/A tests a year: 0.7 false winners looking once, 4.9 peeking daily.
