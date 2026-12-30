-- Part 4c: trade ideas with their history, risk limits, loss stops, the kill switch and the gate.

-- One row for each trade idea, from the first thought to the last sale. Days are market days.
CREATE TABLE theses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    symbol text NOT NULL CHECK (length(symbol) BETWEEN 1 AND 40),
    market text NOT NULL CHECK (market IN ('IN', 'US')),
    kind text NOT NULL CHECK (length(kind) <= 60),
    short boolean NOT NULL DEFAULT false,
    -- Money for one point of price: 1 for shares, the lot size for one futures contract.
    point_value numeric NOT NULL DEFAULT 1 CHECK (point_value > 0),
    statement text NOT NULL CHECK (length(statement) BETWEEN 1 AND 4000),
    -- Reasons, what would prove it wrong, sector, score and where it came from.
    about jsonb NOT NULL DEFAULT '{}',
    status text NOT NULL DEFAULT 'idea' CHECK (status IN
        ('idea', 'entry_ready', 'active', 'partly_closed', 'closed', 'invalidated')),
    planned_entry numeric CHECK (planned_entry > 0),
    stop numeric CHECK (stop > 0),
    target numeric CHECK (target > 0),
    made_on date NOT NULL,
    opened_on date,
    closed_on date,
    quantity numeric NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    average_entry numeric CHECK (average_entry > 0),
    -- Everything ever bought, in today's share count, for the yearly and per-trade results.
    bought numeric NOT NULL DEFAULT 0,
    entry_charges_left numeric NOT NULL DEFAULT 0,
    risk_at_open numeric,
    realised numeric NOT NULL DEFAULT 0,
    close_reason text NOT NULL DEFAULT '',
    review_every integer NOT NULL DEFAULT 30 CHECK (review_every BETWEEN 1 AND 730),
    next_review date,
    review_state text NOT NULL DEFAULT 'ok' CHECK (review_state IN ('ok', 'warn', 'review')),
    lessons text NOT NULL DEFAULT '',
    -- Worst and best price while held, in percent of the entry. Never replaced by nothing.
    mae_percent numeric,
    mfe_percent numeric,
    measured jsonb,
    -- The same idea from the same source is kept once.
    fingerprint text NOT NULL,
    made_at timestamptz NOT NULL DEFAULT now(),
    changed_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, fingerprint),
    UNIQUE (tenant_id, id),
    CHECK ((status IN ('active', 'partly_closed')) = (quantity > 0))
);
CREATE INDEX ON theses (tenant_id, status);
CREATE INDEX ON theses (tenant_id, next_review) WHERE next_review IS NOT NULL;

-- Everything that happened to an idea. Rows are added, never changed.
CREATE TABLE thesis_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    thesis_id uuid NOT NULL,
    -- The run and step that did it. A repeated step finds its own row and does nothing.
    key text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('made', 'ready', 'opened', 'added', 'reduced', 'closed',
        'invalidated', 'split', 'changed', 'reviewed', 'note', 'lessons', 'measured', 'removed')),
    status text NOT NULL,
    day date NOT NULL,
    -- The exact moment, when it is known.
    at timestamptz,
    quantity numeric,
    price numeric,
    charges numeric,
    realised numeric,
    note text NOT NULL DEFAULT '',
    details jsonb NOT NULL DEFAULT '{}',
    saved_at timestamptz NOT NULL DEFAULT now(),
    -- A correction is a new row that names the wrong one. Both stay. A row counts until another
    -- one replaces it; `place` is the first row's id, so the order of the trade does not change.
    replaces bigint,
    place bigint,
    UNIQUE (tenant_id, key),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, replaces),
    CHECK ((replaces IS NULL) = (place IS NULL)),
    FOREIGN KEY (tenant_id, replaces) REFERENCES thesis_events (tenant_id, id),
    FOREIGN KEY (tenant_id, thesis_id) REFERENCES theses (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX ON thesis_events (thesis_id, id);
CREATE INDEX ON thesis_events (tenant_id, day) WHERE realised IS NOT NULL;

-- Your own risk limits. The newest row counts; the older ones are the history.
CREATE TABLE risk_limits (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    key text NOT NULL,
    limits jsonb NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key)
);

-- A loss limit that was hit. It stays until its time is over, whatever changes afterwards.
CREATE TABLE risk_trips (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    market text NOT NULL CHECK (market IN ('IN', 'US')),
    rule text NOT NULL CHECK (rule IN ('daily_loss', 'weekly_loss', 'monthly_loss', 'losing_streak')),
    day date NOT NULL,
    observed numeric NOT NULL,
    threshold numeric NOT NULL,
    sessions integer NOT NULL DEFAULT 1 CHECK (sessions >= 1),
    -- The newest journal entry that was known then. Only a correction of one of those can lift it.
    known_up_to bigint NOT NULL DEFAULT 0,
    -- 0, and one more after each lift, so a lifted stop never hides a real one of the same day.
    round integer NOT NULL DEFAULT 0 CHECK (round >= 0),
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, market, rule, day, round),
    UNIQUE (tenant_id, id)
);

-- A stop that rested on a typing mistake. The stop, the wrong entry and the right one all stay.
CREATE TABLE risk_lifts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    trip_id bigint NOT NULL,
    correction_id bigint NOT NULL,
    -- What the loss was with the right values.
    observed numeric NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, trip_id),
    FOREIGN KEY (tenant_id, trip_id) REFERENCES risk_trips (tenant_id, id),
    FOREIGN KEY (tenant_id, correction_id) REFERENCES thesis_events (tenant_id, id)
);

CREATE FUNCTION guard_lift() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM thesis_events e JOIN risk_trips t ON t.id = NEW.trip_id
        WHERE e.id = NEW.correction_id AND e.replaces IS NOT NULL
            AND e.id > t.known_up_to AND e.place <= t.known_up_to
            AND NEW.observed < t.threshold
    ) THEN
        RAISE EXCEPTION 'only a correction of what a stop rested on can lift it';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_lift BEFORE INSERT ON risk_lifts
    FOR EACH ROW EXECUTE FUNCTION guard_lift();

-- Every answer of the loss stop and of the check before a trade.
CREATE TABLE risk_checks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    key text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('breaker', 'gate')),
    market text NOT NULL CHECK (market IN ('IN', 'US')),
    day date NOT NULL,
    decision text NOT NULL,
    details jsonb NOT NULL DEFAULT '{}',
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key)
);
CREATE INDEX ON risk_checks (tenant_id, kind, id DESC);

-- Your own trading rules, which the gate asks about before each trade.
CREATE TABLE risk_rules (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    key text NOT NULL,
    rule_id text NOT NULL CHECK (rule_id ~ '^[a-z0-9][a-z0-9-]{0,59}$'),
    -- A changed or stopped rule is a new row, so what applied on a day can be read back.
    version integer NOT NULL CHECK (version >= 1),
    text text NOT NULL CHECK (length(text) BETWEEN 1 AND 1000),
    from_day date NOT NULL,
    review_after date,
    ends_on date,
    stopped boolean NOT NULL DEFAULT false,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key),
    UNIQUE (tenant_id, rule_id, version)
);

ALTER TABLE approvals ADD UNIQUE (tenant_id, id);

-- The kill switch. The newest row counts. No row means: nobody has allowed orders yet.
CREATE TABLE risk_switch (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    -- Set by the trigger, one after the other, so "newest" has only one meaning.
    version integer NOT NULL,
    key text NOT NULL,
    stopped boolean NOT NULL,
    reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 500),
    approval_id uuid UNIQUE,
    set_by text NOT NULL DEFAULT session_user,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key),
    UNIQUE (tenant_id, version),
    FOREIGN KEY (tenant_id, approval_id) REFERENCES approvals (tenant_id, id)
);

CREATE FUNCTION guard_switch() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE newest integer;
BEGIN
    -- Two changes at once wait for each other. A stop can never be lost behind an older "allow".
    PERFORM pg_advisory_xact_lock(hashtextextended('risk_switch:' || NEW.tenant_id, 0));
    SELECT COALESCE(max(version), 0) INTO newest FROM risk_switch WHERE tenant_id = NEW.tenant_id;
    NEW.version := newest + 1;
    -- The session's own user: SET ROLE cannot hide it.
    NEW.set_by := session_user;
    -- The yes of a person covers the switch as that person saw it, and no later stop.
    IF NOT NEW.stopped AND is_a_program() AND NOT EXISTS (
        SELECT 1 FROM approvals WHERE id = NEW.approval_id AND tenant_id = NEW.tenant_id
            AND action = 'risk.allow_orders' AND status = 'used'
            AND (given ->> 'version')::integer = newest
    ) THEN
        RAISE EXCEPTION 'only a person can turn the kill switch off';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_switch BEFORE INSERT ON risk_switch
    FOR EACH ROW EXECUTE FUNCTION guard_switch();

DO $$
DECLARE name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['theses', 'thesis_events', 'risk_limits', 'risk_trips',
                                'risk_lifts', 'risk_checks', 'risk_rules', 'risk_switch'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY own_space ON %I USING (tenant_id = current_tenant()) '
                       'WITH CHECK (tenant_id = current_tenant())', name);
        EXECUTE format('GRANT SELECT ON %I TO finbuzz_app', name);
        EXECUTE format('GRANT INSERT ON %I TO finbuzz_worker', name);
    END LOOP;
END $$;
GRANT UPDATE ON theses TO finbuzz_worker;
-- Anyone may stop. The web app can do it even when the worker is not running.
GRANT INSERT ON risk_switch TO finbuzz_app;
