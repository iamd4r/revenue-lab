-- Time decay: weight halves every 7 days before creation, then normalised
-- so each opportunity's credit sums to 1.
WITH weighted AS (
    SELECT opportunity_id, touch_id, channel,
           pow(0.5, days_before_opp / 7.0) AS w
    FROM opp_paths
)
SELECT opportunity_id, touch_id, channel,
       w / sum(w) OVER (PARTITION BY opportunity_id) AS credit
FROM weighted;
