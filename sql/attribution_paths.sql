-- Touch paths: every touch on the opportunity's account that happened
-- strictly before the opportunity was created. Touches logged after creation
-- (reps keep calling open deals) cannot have caused the opportunity, so they
-- are excluded here and by every method below.
CREATE OR REPLACE TEMP VIEW opp_paths AS
SELECT
    o.opportunity_id,
    t.touch_id,
    t.channel,
    t.touched_at,
    date_diff('second', t.touched_at, o.created_at) / 86400.0 AS days_before_opp,
    row_number() OVER (PARTITION BY o.opportunity_id ORDER BY t.touched_at, t.touch_id) AS pos,
    count(*) OVER (PARTITION BY o.opportunity_id) AS n_touches
FROM opportunities o
JOIN touches t
  ON t.account_id = o.account_id
 AND t.touched_at < o.created_at;
