# How the data is built

Everything in Revenue Lab runs on **simulated data**. No real companies, contacts or deals are involved. The generator is [`lab/generate.py`](../lab/generate.py). It is seeded (default seed 7), so the same seed always produces the same tables and the same ground truth. Rebuild with:

```sh
python -m lab generate            # writes data/revenue_lab.duckdb and data/ground_truth.json
python -m lab generate --seed 12  # a different draw of the same world
```

The DuckDB file (about 5 MB) is not committed. `data/ground_truth.json` is committed so the planted values can be read without running anything.

The point of simulating is that the causal effects are known. Each analysis method can then be scored against them. Simulation also means the results only show how the methods behave **in this world**. A real team's data will have problems this generator does not model (see [Limits of the simulation](#limits-of-the-simulation)).

## Tables

| Table | Rows (seed 7) | Columns |
| --- | ---: | --- |
| `accounts` | 3,000 | `account_id`, `employees`, `industry`, `state`, `fit_tier` (A, B, C) |
| `contacts` | 7,809 | `contact_id`, `account_id`, `title` |
| `touches` | 32,361 | `touch_id`, `account_id`, `contact_id` (null for paid ads), `channel`, `variant` (A or B for email, else null), `touched_at` |
| `opportunities` | 351 | `opportunity_id`, `account_id`, `created_at`, `stage`, `amount`, `closed_won` |
| `sequence_enrollments` | 5,833 | `contact_id`, `account_id`, `variant`, `enrolled_at`, `positive_reply`, `replied_at` |

Row counts come from `reports/results.json` (`dataset.rows`), produced by `python -m lab report`.

## Assumptions, in the order the generator applies them

### Accounts

1. **Size.** Employees are log-normal around 150 (sd 1.0 on the log scale), clipped to 5 to 20,000.
2. **Industry.** Eight industries with fixed shares (10% to 14% each). Logistics, Manufacturing and Healthcare are the "target" industries.
3. **State.** Ten Southeastern and Gulf states with fixed shares. State has no effect on anything; it is there so the table looks like a CRM export.
4. **Fit tier.** A hidden fit score = 0.55 x ln(employees / 150) + 0.70 x target industry + normal noise (sd 0.45). The top 15% of accounts by fit score are tier A, the next 35% tier B, the rest tier C. Reps and analysts see the tier, not the score.

### Contacts

5. Each account has 1 + Poisson(1.6) contacts, capped at 5. Titles are drawn uniformly from seven HR and operations titles and have no effect.

### Who gets touched (the planted confounder)

6. **Exposure depends on fit tier only.** For each channel, an account is exposed with a probability that depends on its tier:

   | Channel | Tier A | Tier B | Tier C | Touches per exposed account |
   | --- | ---: | ---: | ---: | --- |
   | Email sequence | 85% | 80% | 70% | 4 steps per contact (days 0, 3, 7, 12), stops after a reply |
   | Cold call | 85% | 45% | 15% | 1 + Poisson(4.0 / 1.5 / 0.5) by tier |
   | LinkedIn | 70% | 40% | 20% | 1 + Poisson(3.0 / 1.0 / 0.3) by tier |
   | Event | 15% | 10% | 5% | 1 |
   | Paid ad | 40% | 40% | 40% | 1 + Poisson(1.5) |
   | Referral | 6% | 4% | 2% | 1 |

   This is the trap. Tier A accounts are bigger and more often in target industries, so they open more opportunities whatever reps do. Reps also call and message them far more. A method that credits whatever touched the opportunity will over-credit cold calls and LinkedIn.
7. Channels are drawn independently of each other **given the tier**. Within a tier, being called says nothing about size or industry. This is what makes the tier-stratified estimate unbiased here; it is a strong assumption that real data rarely meets.
8. Touch dates are uniform over the first 150 days of a 182-day window starting 2026-01-05. Email sequences start uniformly between day 0 and day 138.

### Opportunities

9. **Whether an account opens an opportunity** is one draw from a logistic model:

   logit P(opportunity) = -3.00 + 0.55 x ln(employees / 150) + 0.70 x target industry + 0.35 x email + 0.10 x cold call + 0.08 x LinkedIn + 0.70 x event + 0.05 x paid ad + 1.40 x referral

   where each channel term is 1 if the account was exposed to that channel. These are the **planted lead-score coefficients** and the **planted channel effects**. Effects are on the log-odds scale and do not depend on the number of touches: the first touch of a channel does the work, repeat touches add nothing.
10. **When.** If the account was touched, the opportunity is created 1 to 21 days after its last pre-planned touch, so every causal touch precedes it. Untouched accounts that open an opportunity get a random date (inbound).
11. **Follow-up calls.** After an opportunity opens, reps log 0 to 2 more cold calls. These have no causal effect. Every analysis must drop touches on or after `created_at`; the SQL does this in [`sql/attribution_paths.sql`](../sql/attribution_paths.sql) and [`sql/account_exposure.sql`](../sql/account_exposure.sql).
12. **Amount and stage.** Amount is log-normal around $9,000, rising with company size, clipped to $2,000 to $250,000. Win probability rises with size and target industry. Non-won opportunities are Closed Lost, Discovery, Evaluation or Proposal. Amount and stage are descriptive; no analysis here depends on them.

### Email sequence A/B test

13. **Randomisation is per contact**, 50/50, at enrolment. All contacts at an enrolled account start the sequence on the same day.
14. **Outcome:** a positive reply within 14 days. Reply probability = 6.0% for A or 8.0% for B, plus a tier shift (+2.0 pp tier A, 0 tier B, -1.0 pp tier C). The model is additive, so the **planted lift is exactly +2.0 pp** in every tier.
15. The variant has no effect on opportunity creation. Only being in a sequence (email exposure) does.

## What "ground truth" means

`data/ground_truth.json` holds:

- `channels.<channel>.log_odds_effect`: the coefficient from step 9.
- `channels.<channel>.expected_incremental_opps`: for each exposed account, P(opportunity) minus P(opportunity with that one channel switched off), summed over exposed accounts. This is the expected number of opportunities the channel caused in this draw (an average treatment effect on the treated, in opportunities).
- `channels.<channel>.true_incremental_share`: each channel's expected incremental opportunities divided by the six-channel total. Attribution methods are scored against this share.
- `ab_test.true_lift_pp`: +2.0.
- `lead_score.coefficients`: the step 9 coefficients.

Two consequences worth knowing:

- Incremental shares sum to 1 across channels, but only about 150 of the roughly 353 expected opportunities are caused by outbound at all. The rest would have happened anyway. Rule-based attribution hands out 100% of the credit for every opportunity with a touch, including the ones outbound did not cause. Comparing **shares** puts every method on the same footing.
- The truth is an expectation. The data is one random draw. Even a perfect method applied to one draw will miss by some amount, which is why the report also re-runs every method on seeds 1 to 20.

## Limits of the simulation

- One account-level outcome, one opportunity at most per account, no multi-touch interactions, no diminishing returns, no time trend, no seasonality.
- Exposure depends only on an observed variable (tier). Real targeting uses things analysts cannot see, which no observational adjustment fixes.
- Channel effects are constant across accounts and over time.
- Every number in the generator is the builder's choice. None was estimated from real company data.
