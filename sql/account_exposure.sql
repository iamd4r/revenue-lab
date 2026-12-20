-- One row per account: firmographics, whether it opened an opportunity, and a
-- 0/1 flag per channel for "touched by this channel before the opportunity
-- (or at any time, if there is no opportunity)". Used by the incremental
-- estimate and by the lead score.
WITH opp AS (
    SELECT account_id, min(created_at) AS created_at
    FROM opportunities
    GROUP BY account_id
),
pre AS (
    SELECT t.account_id, t.channel
    FROM touches t
    LEFT JOIN opp ON opp.account_id = t.account_id
    WHERE opp.created_at IS NULL OR t.touched_at < opp.created_at
    GROUP BY t.account_id, t.channel
)
SELECT
    a.account_id,
    a.employees,
    a.industry,
    a.fit_tier,
    (opp.account_id IS NOT NULL)::INTEGER AS has_opp,
    max(CASE WHEN pre.channel = 'email'     THEN 1 ELSE 0 END) AS email,
    max(CASE WHEN pre.channel = 'cold_call' THEN 1 ELSE 0 END) AS cold_call,
    max(CASE WHEN pre.channel = 'linkedin'  THEN 1 ELSE 0 END) AS linkedin,
    max(CASE WHEN pre.channel = 'event'     THEN 1 ELSE 0 END) AS event,
    max(CASE WHEN pre.channel = 'paid_ad'   THEN 1 ELSE 0 END) AS paid_ad,
    max(CASE WHEN pre.channel = 'referral'  THEN 1 ELSE 0 END) AS referral
FROM accounts a
LEFT JOIN opp ON opp.account_id = a.account_id
LEFT JOIN pre ON pre.account_id = a.account_id
GROUP BY ALL
ORDER BY a.account_id;
