-- Business hours run Monday-Friday, 09:00 through 17:00.
-- Friday 16:30 to Monday 09:30 is 1.0 business hour.

CREATE OR REPLACE MACRO business_hours(start_ts, end_ts) AS (
    CASE
        WHEN start_ts IS NULL OR end_ts IS NULL THEN NULL
        WHEN end_ts <= start_ts THEN 0.0
        ELSE (
            SELECT
                coalesce(sum(
                    greatest(
                        0,
                        epoch(
                            least(end_ts, day_start + INTERVAL 17 HOUR)
                            - greatest(start_ts, day_start + INTERVAL 9 HOUR)
                        )
                    ) / 3600.0
                ), 0.0)
            FROM (
                SELECT unnest(
                    generate_series(
                        date_trunc('day', start_ts),
                        date_trunc('day', end_ts),
                        INTERVAL 1 DAY
                    )
                ) AS day_start
            ) AS day_rows
            WHERE isodow(day_start) BETWEEN 1 AND 5
        )
    END
);
