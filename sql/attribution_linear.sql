-- Linear: equal credit to every touch on the path.
SELECT opportunity_id, touch_id, channel, 1.0 / n_touches AS credit
FROM opp_paths;
