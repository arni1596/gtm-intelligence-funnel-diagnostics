ANALYZE lead;
ANALYZE execution;

CREATE TEMP TABLE lead_outcome AS
SELECT x.scenario_id, l.lead_id, l.seller_id, a.segment, l.intent,
       l.arrival_day, l.arrival_day + CASE a.segment
           WHEN 'Enterprise' THEN cfg.enterprise_sla_days ELSE cfg.standard_sla_days END AS due_day,
       x.touch_day, x.touch_day - l.arrival_day AS wait_days,
       x.qualified, x.opportunity, x.won, cfg.horizon_day
FROM execution x
JOIN lead l USING (lead_id)
JOIN account a USING (account_id)
CROSS JOIN settings cfg;

ANALYZE lead_outcome;

CREATE TEMP TABLE classified_outcome AS
SELECT *,
       CASE WHEN intent < 0.25 THEN 'Q1 · 0–<0.25'
            WHEN intent < 0.50 THEN 'Q2 · 0.25–<0.50'
            WHEN intent < 0.75 THEN 'Q3 · 0.50–<0.75'
            ELSE 'Q4 · 0.75–1.00' END AS intent_band,
       CASE WHEN touch_day <= due_day THEN 'met'
            WHEN touch_day IS NOT NULL OR due_day <= horizon_day THEN 'breached'
            ELSE 'pending' END AS sla_status
FROM lead_outcome;

CREATE TEMP VIEW funnel AS
WITH stages AS (
    SELECT o.scenario_id, o.segment, s.step, s.stage,
           COUNT(*) FILTER (WHERE s.reached) AS reached
    FROM lead_outcome o
    CROSS JOIN LATERAL (VALUES
        (1, 'Lead', true), (2, 'First touch', o.touch_day IS NOT NULL),
        (3, 'Qualified', o.qualified), (4, 'Opportunity', o.opportunity), (5, 'Won', o.won)
    ) s(step, stage, reached)
    GROUP BY GROUPING SETS ((o.scenario_id, o.segment, s.step, s.stage), (o.scenario_id, s.step, s.stage))
), comparison AS (
    SELECT *, LAG(reached) OVER (PARTITION BY scenario_id, segment ORDER BY step) AS prior_stage,
           FIRST_VALUE(reached) OVER (PARTITION BY scenario_id, segment ORDER BY step) AS lead_count
    FROM stages
)
SELECT scenario_id, COALESCE(segment, 'All segments') AS segment, step, stage, reached,
       prior_stage - reached AS lost_from_prior,
       ROUND(reached::numeric / NULLIF(prior_stage, 0), 4) AS stage_conversion_rate,
       ROUND(reached::numeric / NULLIF(lead_count, 0), 4) AS lead_conversion_rate
FROM comparison
ORDER BY scenario_id, segment NULLS FIRST, step;

CREATE TEMP VIEW funnel_weekly AS
WITH cohorts AS (
    SELECT scenario_id, arrival_day / 7 + 1 AS cohort_week,
           COUNT(*) AS leads,
           COUNT(touch_day) AS touched,
           COUNT(*) FILTER (WHERE qualified) AS qualified,
           COUNT(*) FILTER (WHERE opportunity) AS opportunities,
           COUNT(*) FILTER (WHERE won) AS won
    FROM lead_outcome
    GROUP BY scenario_id, arrival_day / 7 + 1
), rated AS (
    SELECT *, ROUND(won::numeric / leads, 4) AS lead_to_win_rate
    FROM cohorts
)
SELECT *, lead_to_win_rate - LAG(lead_to_win_rate) OVER (
           PARTITION BY scenario_id ORDER BY cohort_week
       ) AS change_vs_prior_week_rate
FROM rated
ORDER BY scenario_id, cohort_week;

CREATE TEMP TABLE daily_capacity AS
WITH arrivals AS (
    SELECT seller_id, arrival_day AS day, COUNT(*) AS arrivals
    FROM lead GROUP BY seller_id, arrival_day
), touches AS (
    SELECT scenario_id, seller_id, touch_day AS day, COUNT(*) AS touches
    FROM lead_outcome WHERE touch_day IS NOT NULL
    GROUP BY scenario_id, seller_id, touch_day
), grid AS (
    SELECT s.scenario_id, t.seller_id, calendar.day,
           GREATEST(1, t.daily_capacity * s.capacity_pct / 100) AS available_slots,
           COALESCE(a.arrivals, 0) AS arrivals, COALESCE(h.touches, 0) AS touches
    FROM scenario s
    CROSS JOIN seller t
    CROSS JOIN settings cfg
    CROSS JOIN LATERAL generate_series(0, cfg.horizon_day) calendar(day)
    LEFT JOIN arrivals a ON a.seller_id = t.seller_id AND a.day = calendar.day
    LEFT JOIN touches h ON h.scenario_id = s.scenario_id AND h.seller_id = t.seller_id AND h.day = calendar.day
)
SELECT *, SUM(arrivals - touches) OVER (
              PARTITION BY scenario_id, seller_id ORDER BY day ROWS UNBOUNDED PRECEDING
          ) AS open_backlog
FROM grid;

ANALYZE daily_capacity;

CREATE TEMP VIEW seller_capacity AS
WITH queue AS (
    SELECT scenario_id, seller_id, SUM(arrivals) AS assigned_leads,
           SUM(touches) AS worked_leads, SUM(available_slots) AS available_slots,
           COUNT(*) FILTER (WHERE touches = available_slots) AS saturated_days,
           MAX(open_backlog) AS peak_backlog,
           SUM(arrivals - touches) AS ending_backlog
    FROM daily_capacity GROUP BY scenario_id, seller_id
), sla AS (
    SELECT scenario_id, seller_id,
           COUNT(*) FILTER (WHERE sla_status = 'breached') AS breached,
           COUNT(*) FILTER (WHERE sla_status <> 'pending') AS assessed
    FROM classified_outcome GROUP BY scenario_id, seller_id
)
SELECT queue.scenario_id, queue.seller_id, assigned_leads, worked_leads, available_slots,
       ROUND(worked_leads::numeric / available_slots, 4) AS utilization_rate,
       saturated_days, peak_backlog, ending_backlog, breached,
       ROUND(breached::numeric / NULLIF(assessed, 0), 4) AS sla_breach_rate,
       DENSE_RANK() OVER (PARTITION BY queue.scenario_id ORDER BY ending_backlog DESC) AS backlog_rank
FROM queue JOIN sla USING (scenario_id, seller_id)
ORDER BY queue.scenario_id, backlog_rank, queue.seller_id;

CREATE TEMP TABLE sla_daily AS
WITH deadlines AS (
    SELECT scenario_id, due_day, COUNT(*) AS due_leads,
           COUNT(*) FILTER (WHERE sla_status = 'breached') AS new_breaches
    FROM classified_outcome
    GROUP BY scenario_id, due_day
), expired_closed AS (
    SELECT scenario_id, touch_day, COUNT(*) AS late_touches
    FROM classified_outcome WHERE touch_day > due_day
    GROUP BY scenario_id, touch_day
), daily AS (
    SELECT c.scenario_id, c.day, SUM(c.arrivals) AS arrivals, SUM(c.touches) AS touches,
           SUM(c.open_backlog) AS open_backlog, COALESCE(d.due_leads, 0) AS due_leads,
           COALESCE(d.new_breaches, 0) AS new_breaches, COALESCE(e.late_touches, 0) AS late_touches
    FROM daily_capacity c
    LEFT JOIN deadlines d ON d.scenario_id = c.scenario_id AND d.due_day = c.day
    LEFT JOIN expired_closed e ON e.scenario_id = c.scenario_id AND e.touch_day = c.day
    GROUP BY c.scenario_id, c.day, d.due_leads, d.new_breaches, e.late_touches
), monitor AS (
    SELECT *, SUM(new_breaches - late_touches) OVER w AS expired_open,
           SUM(new_breaches) OVER rw AS trailing_7d_breaches,
           SUM(due_leads) OVER rw AS trailing_7d_due
    FROM daily
    WINDOW w AS (PARTITION BY scenario_id ORDER BY day ROWS UNBOUNDED PRECEDING),
           rw AS (PARTITION BY scenario_id ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
)
SELECT *, ROUND(trailing_7d_breaches::numeric / NULLIF(trailing_7d_due, 0), 4) AS trailing_7d_breach_rate,
       CASE WHEN day >= 6 AND trailing_7d_due >= 30
            AND trailing_7d_breaches::numeric / NULLIF(trailing_7d_due, 0) >= 0.15
            THEN 'Alert' ELSE 'OK' END AS monitor_status
FROM monitor
ORDER BY scenario_id, day;

CREATE TEMP VIEW sla_segments AS
WITH breakdown AS (
    SELECT scenario_id, segment, intent_band, COUNT(*) AS leads,
           COUNT(*) FILTER (WHERE sla_status = 'met') AS met,
           COUNT(*) FILTER (WHERE sla_status = 'breached') AS breached,
           COUNT(*) FILTER (WHERE sla_status = 'pending') AS pending,
           PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY wait_days)
               FILTER (WHERE touch_day IS NOT NULL) AS p95_wait_days
    FROM classified_outcome
    GROUP BY GROUPING SETS ((scenario_id, segment), (scenario_id, intent_band))
)
SELECT scenario_id, CASE WHEN segment IS NULL THEN 'Intent band' ELSE 'Segment' END AS dimension,
       COALESCE(segment, intent_band) AS cohort, leads, met, breached, pending,
       ROUND(breached::numeric / NULLIF(met + breached, 0), 4) AS sla_breach_rate,
       ROUND(p95_wait_days::numeric, 2) AS p95_wait_days
FROM breakdown
ORDER BY scenario_id, dimension, cohort;

CREATE TEMP TABLE scenario_summary AS
WITH counts AS (
    SELECT scenario_id, COUNT(*) AS leads, COUNT(touch_day) AS touched,
           COUNT(*) FILTER (WHERE touch_day IS NULL) AS backlog,
           COUNT(*) FILTER (WHERE qualified) AS qualified,
           COUNT(*) FILTER (WHERE opportunity) AS opportunities,
           COUNT(*) FILTER (WHERE won) AS won,
           COUNT(*) FILTER (WHERE sla_status = 'breached') AS sla_breaches,
           COUNT(*) FILTER (WHERE sla_status = 'pending') AS sla_pending,
           COUNT(*) FILTER (WHERE sla_status = 'met') AS sla_met,
           AVG(wait_days) AS mean_wait_days
    FROM classified_outcome GROUP BY scenario_id
)
SELECT c.scenario_id, s.capacity_pct, CASE WHEN s.intent_priority THEN 'Intent' ELSE 'FIFO' END AS policy,
       leads, touched, backlog, qualified, opportunities, won,
       ROUND(won::numeric / leads, 4) AS lead_to_win_rate,
       sla_breaches, sla_pending, sla_met,
       ROUND(sla_breaches::numeric / NULLIF(sla_breaches + sla_met, 0), 4) AS sla_breach_rate,
       ROUND(mean_wait_days, 2) AS mean_wait_days
FROM counts c JOIN scenario s USING (scenario_id)
ORDER BY s.capacity_pct, s.intent_priority;

ANALYZE scenario_summary;

CREATE TEMP VIEW validation AS
SELECT 'Prototype cohort dimensions' AS test,
       (SELECT COUNT(*) FROM lead) = 12000 AND (SELECT COUNT(*) FROM seller) = 30
           AND (SELECT COUNT(*) FROM account) = 600 AS passed
UNION ALL SELECT 'Single outcome per scenario and lead', (SELECT COUNT(*) FROM execution) =
       (SELECT COUNT(*) FROM lead) * (SELECT COUNT(*) FROM scenario)
UNION ALL SELECT 'First touch follows arrival', NOT EXISTS (
       SELECT 1 FROM lead_outcome WHERE touch_day < arrival_day)
UNION ALL SELECT 'Daily capacity is not exceeded', NOT EXISTS (
       SELECT 1 FROM daily_capacity WHERE touches > available_slots)
UNION ALL SELECT 'Daily backlog stays nonnegative', NOT EXISTS (
       SELECT 1 FROM daily_capacity WHERE open_backlog < 0)
UNION ALL SELECT 'Expired backlog stays between zero and total open backlog', NOT EXISTS (
       SELECT 1 FROM sla_daily WHERE expired_open < 0 OR expired_open > open_backlog)
UNION ALL SELECT 'Horizon unworked leads match end-of-day backlog', NOT EXISTS (
       SELECT 1 FROM scenario_summary JOIN sla_daily USING (scenario_id)
       CROSS JOIN settings WHERE day = horizon_day AND backlog <> open_backlog)
UNION ALL SELECT 'Horizon SLA partitions reconcile', NOT EXISTS (
       SELECT 1 FROM scenario_summary WHERE sla_met + sla_breaches + sla_pending <> leads)
UNION ALL SELECT 'Weekly cohorts cover all leads', NOT EXISTS (
       SELECT 1 FROM funnel_weekly GROUP BY scenario_id HAVING SUM(leads) <> (SELECT COUNT(*) FROM lead))
UNION ALL SELECT 'Funnel counts reconcile to scenario summaries', NOT EXISTS (
       SELECT 1 FROM funnel f JOIN scenario_summary s USING (scenario_id)
       WHERE f.segment = 'All segments'
         AND f.reached <> CASE f.step WHEN 1 THEN s.leads WHEN 2 THEN s.touched WHEN 3 THEN s.qualified
                            WHEN 4 THEN s.opportunities ELSE s.won END)
UNION ALL SELECT 'Cumulative due-day breaches match horizon breaches', NOT EXISTS (
       SELECT 1 FROM sla_daily d JOIN scenario_summary s USING (scenario_id)
       GROUP BY s.scenario_id, s.sla_breaches HAVING SUM(d.new_breaches) <> s.sla_breaches);
