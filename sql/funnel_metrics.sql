-- Lead-level SLA inputs and stage timing.
-- The SLA target is applied by src/sla_engine.py.

CREATE OR REPLACE TEMP VIEW lead_response AS
SELECT
    funnel_events.lead_id,
    any_value(funnel_events.segment) AS segment,
    any_value(funnel_events.amount) AS amount,
    min(funnel_events.created_ts) AS created_ts,
    min(funnel_events.event_ts) FILTER (WHERE funnel_events.assigned) AS first_response_ts,
    arg_min(funnel_events.rep_id, funnel_events.event_ts) FILTER (WHERE funnel_events.assigned) AS rep_id,
    arg_max(funnel_events.to_stage, funnel_events.event_ts) AS current_stage,
    bool_or(funnel_events.assigned) AS ever_assigned
FROM funnel_events
GROUP BY funnel_events.lead_id;

CREATE OR REPLACE TEMP VIEW observation_cutoff AS
SELECT max(funnel_events.event_ts) AS cutoff_ts
FROM funnel_events;

CREATE OR REPLACE TEMP VIEW lead_sla AS
SELECT
    lead_response.lead_id,
    lead_response.segment,
    lead_response.amount,
    lead_response.created_ts,
    lead_response.first_response_ts,
    lead_response.rep_id,
    lead_response.current_stage,
    lead_response.ever_assigned,
    CASE
        WHEN lead_response.first_response_ts IS NULL THEN NULL
        ELSE epoch(lead_response.first_response_ts - lead_response.created_ts) / 3600.0
    END AS raw_response_hours,
    CASE
        WHEN lead_response.first_response_ts IS NULL
            THEN business_hours(lead_response.created_ts, observation_cutoff.cutoff_ts)
        ELSE business_hours(lead_response.created_ts, lead_response.first_response_ts)
    END AS business_response_hours,
    lead_response.current_stage NOT IN ('Closed Won', 'Closed Lost') AS is_open
FROM lead_response
CROSS JOIN observation_cutoff;

CREATE OR REPLACE TEMP VIEW stage_spans AS
SELECT
    funnel_events.lead_id,
    funnel_events.to_stage AS stage_name,
    funnel_events.event_ts AS entered_ts,
    lead(funnel_events.event_ts) OVER (
        PARTITION BY funnel_events.lead_id
        ORDER BY funnel_events.event_ts, funnel_events.event_id
    ) AS left_ts
FROM funnel_events;
