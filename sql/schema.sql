CREATE TEMP TABLE settings (
    horizon_day smallint CHECK (horizon_day BETWEEN 0 AND 365),
    enterprise_sla_days smallint CHECK (enterprise_sla_days >= 0),
    standard_sla_days smallint CHECK (standard_sla_days >= 0)
);
INSERT INTO settings VALUES (89, 0, 1);

CREATE TEMP TABLE account (
    account_id integer PRIMARY KEY,
    segment text NOT NULL CHECK (segment IN ('SMB', 'Midmarket', 'Enterprise'))
);
CREATE TEMP TABLE seller (
    seller_id integer PRIMARY KEY,
    daily_capacity smallint NOT NULL CHECK (daily_capacity > 0)
);
CREATE TEMP TABLE lead (
    lead_id integer PRIMARY KEY,
    account_id integer NOT NULL REFERENCES account,
    seller_id integer NOT NULL REFERENCES seller,
    arrival_day smallint NOT NULL CHECK (arrival_day BETWEEN 0 AND 89),
    intent numeric NOT NULL CHECK (intent BETWEEN 0 AND 1)
);
CREATE TEMP TABLE scenario (
    scenario_id text PRIMARY KEY,
    capacity_pct smallint NOT NULL CHECK (capacity_pct > 0),
    intent_priority boolean NOT NULL,
    UNIQUE (capacity_pct, intent_priority)
);
CREATE TEMP TABLE execution (
    scenario_id text NOT NULL REFERENCES scenario,
    lead_id integer NOT NULL REFERENCES lead,
    touch_day smallint CHECK (touch_day BETWEEN 0 AND 89),
    qualified boolean NOT NULL,
    opportunity boolean NOT NULL,
    won boolean NOT NULL,
    PRIMARY KEY (scenario_id, lead_id),
    CHECK (touch_day IS NOT NULL OR NOT qualified),
    CHECK (qualified OR NOT opportunity),
    CHECK (opportunity OR NOT won)
);
