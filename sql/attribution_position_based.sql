-- Position based (U-shaped): 40% first, 40% last, 20% shared by the middle.
-- One touch gets 100%; two touches get 50% each.
SELECT opportunity_id, touch_id, channel,
       CASE
           WHEN n_touches = 1 THEN 1.0
           WHEN n_touches = 2 THEN 0.5
           WHEN pos = 1 OR pos = n_touches THEN 0.4
           ELSE 0.2 / (n_touches - 2)
       END AS credit
FROM opp_paths;
