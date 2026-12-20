-- Last touch: 100% of the credit to the final touch before creation.
SELECT opportunity_id, touch_id, channel, 1.0 AS credit
FROM opp_paths
WHERE pos = n_touches;
