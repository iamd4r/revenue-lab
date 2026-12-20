-- First touch: 100% of the credit to the earliest touch.
SELECT opportunity_id, touch_id, channel, 1.0 AS credit
FROM opp_paths
WHERE pos = 1;
