-- Capacity what-if inputs. Assignment itself runs in src/sla_engine.py
-- because each lead consumes the next free rep slot in timestamp order.

CREATE OR REPLACE TEMP VIEW lead_arrivals AS
SELECT
    lead_id,
    min(created_ts) AS created_ts,
    any_value(segment) AS segment,
    any_value(amount) AS amount
FROM funnel_events
GROUP BY lead_id
ORDER BY created_ts, lead_id;
