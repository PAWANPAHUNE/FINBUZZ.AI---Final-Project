-- Part 4a: market data. Shared by everyone, because it holds nothing about anyone.
-- Only the fetch program writes it. It can see this schema and no run, holding or memory.

DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'finbuzz_fetcher') THEN
        CREATE ROLE finbuzz_fetcher LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END $$;

CREATE SCHEMA market;

-- "Please get this." The worker writes one, the fetch program answers it. Kept as the record of
-- what was asked for, from whom, and when. Never an address: only names from fixed lists.
CREATE TABLE market.requests (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source text NOT NULL CHECK (source ~ '^[a-z_]{2,30}$'),
    dataset text NOT NULL CHECK (dataset ~ '^[a-z_]{2,30}$'),
    market text NOT NULL DEFAULT '' CHECK (length(market) <= 10),
    key text NOT NULL DEFAULT '' CHECK (length(key) <= 200),
    start_day date NOT NULL DEFAULT '1900-01-01',
    end_day date NOT NULL DEFAULT '2999-12-31',
    -- The founder switched on a source that is off until then. Written by a trigger below.
    chosen boolean NOT NULL DEFAULT false,
    -- Asked by the daily archive, not for somebody's work.
    daily boolean NOT NULL DEFAULT false,
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'working', 'done', 'failed')),
    reason_code text NOT NULL DEFAULT '',
    reason text NOT NULL DEFAULT '',
    rows integer NOT NULL DEFAULT 0,
    hash text NOT NULL DEFAULT '',
    -- What a search found, as market:symbol, best first.
    names text[] NOT NULL DEFAULT '{}',
    -- Only from a source whose terms do not allow keeping it. Emptied after ten minutes.
    reply jsonb,
    -- How often the fetch program began with it. After three times it is given up.
    attempts integer NOT NULL DEFAULT 0,
    asked_at timestamptz NOT NULL DEFAULT now(),
    done_at timestamptz
);
CREATE UNIQUE INDEX one_open_request ON market.requests
    (source, dataset, market, key, start_day, end_day) WHERE status IN ('queued', 'working');
CREATE INDEX ON market.requests (source, dataset, market, key, done_at DESC);
CREATE INDEX ON market.requests (id) WHERE status = 'queued';

-- Which days of a dataset a source has told us, without a hole. Prices come with every split and
-- dividend, so this also says until when a split would have been noticed.
CREATE TABLE market.coverage (
    source text NOT NULL,
    dataset text NOT NULL,
    market text NOT NULL,
    key text NOT NULL,
    first_day date NOT NULL,
    up_to date NOT NULL,
    begun_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source, dataset, market, key)
);

-- What the fetch program knows about each source: is it set up, does it answer, does it rest.
CREATE TABLE market.source_state (
    source text PRIMARY KEY,
    missing text NOT NULL DEFAULT '',
    failures integer NOT NULL DEFAULT 0,
    rests_until timestamptz,
    last_ok timestamptz,
    last_failed timestamptz,
    problem text NOT NULL DEFAULT '',
    checked_at timestamptz,
    check_result text NOT NULL DEFAULT '',
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE market.fetch_beat (
    one boolean PRIMARY KEY DEFAULT true CHECK (one), at timestamptz NOT NULL
);

-- The days for which the daily archive was started.
CREATE TABLE market.daily (
    day date PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), asked integer NOT NULL DEFAULT 0
);

-- Whether the founder switched this source on. Only a person can change that setting, and no
-- program can claim it: the trigger looks it up again for every request.
CREATE FUNCTION market.switched_on(p_source text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT EXISTS (
    SELECT FROM public.settings s JOIN auth.users u ON u.tenant_id = s.tenant_id
    WHERE u.user_class = 'founder' AND s.name = 'use:' || p_source AND s.value = 'true'::jsonb
) $$;
CREATE FUNCTION market.look_up_switch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.chosen := market.switched_on(NEW.source);
    RETURN NEW;
END $$;
CREATE TRIGGER look_up_switch BEFORE INSERT OR UPDATE ON market.requests
    FOR EACH ROW EXECUTE FUNCTION market.look_up_switch();

CREATE TABLE market.instruments (
    market text NOT NULL,
    symbol text NOT NULL,
    kind text NOT NULL,
    name text NOT NULL,
    isin text NOT NULL DEFAULT '',
    sector text NOT NULL DEFAULT '',
    industry text NOT NULL DEFAULT '',
    currency text NOT NULL,
    lot_size integer NOT NULL DEFAULT 1,
    listed_on date,
    delisted_on date,
    source text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    -- What one source says stays apart from another's, because their rights differ.
    PRIMARY KEY (market, symbol, source)
);
CREATE INDEX ON market.instruments (isin) WHERE isin <> '';
CREATE TABLE market.renames (
    old text NOT NULL,
    new text NOT NULL,
    day date NOT NULL,
    source text NOT NULL,
    PRIMARY KEY (old, new)
);
CREATE TABLE market.members (
    index_name text NOT NULL,
    symbol text NOT NULL,
    since date NOT NULL,
    until date,
    -- The last day the list speaks about.
    known_to date NOT NULL,
    source text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source, index_name, symbol, since)
);

-- Prices as they were on the exchange that day, never corrected for splits. When a source changes
-- a price later, the old row stays, with the moment it was replaced.
CREATE TABLE market.prices (
    source text NOT NULL,
    market text NOT NULL,
    symbol text NOT NULL,
    day date NOT NULL,
    open double precision NOT NULL,
    high double precision NOT NULL,
    low double precision NOT NULL,
    close double precision NOT NULL,
    volume double precision NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    replaced_at timestamptz,
    PRIMARY KEY (source, market, symbol, day, received_at)
);
CREATE UNIQUE INDEX current_price ON market.prices (source, market, symbol, day)
    WHERE replaced_at IS NULL;
CREATE TABLE market.actions (
    source text NOT NULL,
    market text NOT NULL,
    symbol text NOT NULL,
    kind text NOT NULL,
    ex_day date NOT NULL,
    value double precision NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    replaced_at timestamptz,
    PRIMARY KEY (source, market, symbol, kind, ex_day, received_at)
);
CREATE UNIQUE INDEX current_action ON market.actions (source, market, symbol, kind, ex_day)
    WHERE replaced_at IS NULL;

-- Company figures and economic series. A corrected figure is a new row with its own known_on.
CREATE TABLE market.figures (
    source text NOT NULL,
    market text NOT NULL,
    subject text NOT NULL,
    name text NOT NULL,
    period text NOT NULL,
    period_end date NOT NULL,
    value double precision NOT NULL,
    unit text NOT NULL,
    known_on date NOT NULL,
    known_on_guessed boolean NOT NULL DEFAULT false,
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source, market, subject, name, period, period_end, known_on, received_at)
);
CREATE TABLE market.contracts (
    source text NOT NULL,
    symbol text NOT NULL,
    day date NOT NULL,
    kind text NOT NULL,
    expiry date NOT NULL,
    strike double precision NOT NULL DEFAULT 0,
    open double precision NOT NULL,
    high double precision NOT NULL,
    low double precision NOT NULL,
    close double precision NOT NULL,
    settle double precision NOT NULL,
    volume double precision NOT NULL,
    open_interest double precision NOT NULL,
    oi_change double precision NOT NULL,
    lot_size integer,
    spot double precision,
    received_at timestamptz NOT NULL DEFAULT now(),
    -- A corrected file adds rows; the newest counts.
    PRIMARY KEY (source, symbol, day, kind, expiry, strike, received_at)
);
CREATE TABLE market.news (
    source text NOT NULL,
    id text NOT NULL,
    title text NOT NULL,
    text text NOT NULL DEFAULT '',
    link text NOT NULL,
    kind text NOT NULL,
    symbols text[] NOT NULL DEFAULT '{}',
    published_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source, id)
);
CREATE INDEX ON market.news (published_at DESC);
CREATE INDEX ON market.news USING gin (symbols);
CREATE TABLE market.events (
    source text NOT NULL,
    market text NOT NULL,
    kind text NOT NULL,
    day date NOT NULL,
    symbol text NOT NULL DEFAULT '',
    title text NOT NULL,
    detail text NOT NULL DEFAULT '',
    known_on date,
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source, market, kind, day, symbol, title)
);
-- Days that differ from "open on weekdays", from a holiday list the founder saved.
CREATE TABLE market.special_days (
    market text NOT NULL,
    day date NOT NULL,
    open boolean NOT NULL,
    title text NOT NULL,
    source text NOT NULL,
    PRIMARY KEY (market, day)
);
-- Files that were read, so the same one is not read twice.
CREATE TABLE market.files (
    hash text PRIMARY KEY,
    name text NOT NULL,
    kind text NOT NULL,
    status text NOT NULL CHECK (status IN ('read', 'refused')),
    reason text NOT NULL DEFAULT '',
    first_day date,
    last_day date,
    rows integer NOT NULL DEFAULT 0,
    at timestamptz NOT NULL DEFAULT now()
);

-- Figures of a source whose terms do not allow keeping them leave the record of a run after a day.
-- The fetch program calls this and learns only how many: it may not see any run. A run that waits
-- to go on has a week. The words of the user and the approvals stay.
CREATE FUNCTION market.clear_unkept() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    unkept CONSTANT jsonpath := '$.**.rights ? (@.store == false)';
    cleared integer;
BEGIN
    WITH old AS (
        SELECT r.id FROM runs r
        WHERE r.status NOT IN ('queued', 'running') AND r.result ->> 'reason_code'
              IS DISTINCT FROM 'not_kept'
          AND coalesce(r.finished_at, r.created_at + interval '6 days') < now() - interval '1 day'
          AND (jsonb_path_exists(r.result, unkept) OR EXISTS (
              SELECT FROM run_steps s WHERE s.run_id = r.id
                AND jsonb_path_exists(s.response, unkept)))
        FOR UPDATE SKIP LOCKED
    ), emptied AS (
        UPDATE run_steps s SET request = '{}',
            response = CASE WHEN s.kind = 'model' THEN '{"text": ""}' ELSE '{}' END::jsonb
        FROM old WHERE s.run_id = old.id
    )
    UPDATE runs r SET partial = '', resume_at = NULL,
        status = CASE WHEN r.status = 'paused' THEN 'cancelled' ELSE r.status END,
        finished_at = coalesce(r.finished_at, now()),
        reason_code = 'not_kept',
        reason = 'The terms of a source do not allow keeping its figures, so they were removed '
                 'after a day. Run it again to see new ones',
        result = r.result || '{"status": "missing", "reason_code": "not_kept", "payload": null}'
    FROM old WHERE r.id = old.id;
    GET DIAGNOSTICS cleared = ROW_COUNT;
    RETURN cleared;
END $$;
REVOKE ALL ON FUNCTION market.clear_unkept() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION market.clear_unkept() TO finbuzz_fetcher;

-- A row that was replaced stays as it was, with the true moment of the change.
CREATE FUNCTION market.keep_the_past() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.replaced_at IS NOT NULL THEN RAISE EXCEPTION 'an old version is never changed'; END IF;
    NEW.replaced_at := now();
    RETURN NEW;
END $$;
CREATE TRIGGER keep_the_past BEFORE UPDATE OF replaced_at ON market.prices
    FOR EACH ROW EXECUTE FUNCTION market.keep_the_past();
CREATE TRIGGER keep_the_past BEFORE UPDATE OF replaced_at ON market.actions
    FOR EACH ROW EXECUTE FUNCTION market.keep_the_past();

-- The questions of all users are in one table, so nobody may read through it. These functions
-- answer only somebody who already knows the question.
CREATE FUNCTION market.ask(p_source text, p_dataset text, p_market text, p_key text, p_start date)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = market, pg_temp AS $$
DECLARE made bigint;
BEGIN
    INSERT INTO requests (source, dataset, market, key, start_day)
        VALUES (p_source, p_dataset, p_market, p_key, p_start) ON CONFLICT DO NOTHING;
    -- The same question of two runs is one request.
    SELECT max(id) INTO made FROM requests WHERE (source, dataset, market, key, start_day)
        = (p_source, p_dataset, p_market, p_key, p_start);
    RETURN made;
END $$;
CREATE FUNCTION market.answers(p_ids bigint[], p_keys text[]) RETURNS SETOF market.requests
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = market, pg_temp AS
$$ SELECT r.* FROM unnest(p_ids, p_keys) AS asked (id, key) JOIN requests r USING (id)
   WHERE r.key = asked.key AND r.done_at IS NOT NULL $$;
CREATE FUNCTION market.last_answer(
    p_source text, p_dataset text, p_market text, p_key text, p_start date
) RETURNS SETOF market.requests
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = market, pg_temp AS
$$ SELECT * FROM requests WHERE (source, dataset, market, key)
   = (p_source, p_dataset, p_market, p_key) AND start_day <= p_start AND done_at IS NOT NULL
   ORDER BY done_at DESC LIMIT 1 $$;
CREATE FUNCTION market.covered(p_source text, p_dataset text, p_market text, p_keys text[])
RETURNS SETOF market.coverage
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = market, pg_temp AS
$$ SELECT * FROM coverage WHERE (source, dataset, market) = (p_source, p_dataset, p_market)
   AND key = ANY(p_keys) $$;
CREATE FUNCTION market.answered(p_since timestamptz) RETURNS SETOF text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = market, pg_temp AS
$$ SELECT DISTINCT dataset FROM requests WHERE status = 'done' AND done_at >= p_since $$;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA market FROM PUBLIC;

GRANT USAGE ON SCHEMA market TO finbuzz_app, finbuzz_fetcher;
GRANT SELECT ON market.source_state, market.fetch_beat, market.daily, market.instruments,
    market.renames, market.members, market.prices, market.actions, market.figures,
    market.contracts, market.news, market.events, market.special_days, market.files
    TO finbuzz_app;
GRANT EXECUTE ON FUNCTION market.answers, market.last_answer, market.covered, market.answered
    TO finbuzz_app;
-- The worker may ask. Nothing else.
GRANT EXECUTE ON FUNCTION market.ask TO finbuzz_worker;

GRANT EXECUTE ON FUNCTION market.switched_on, market.look_up_switch, market.keep_the_past,
    market.covered
    TO finbuzz_fetcher;
GRANT SELECT ON ALL TABLES IN SCHEMA market TO finbuzz_fetcher;
GRANT INSERT, UPDATE, DELETE ON market.requests TO finbuzz_fetcher;
GRANT INSERT, UPDATE ON market.source_state, market.fetch_beat, market.daily, market.coverage,
    market.instruments, market.renames, market.special_days, market.files TO finbuzz_fetcher;
-- A member list is always whole, so it takes the place of the one before.
GRANT INSERT, DELETE ON market.members TO finbuzz_fetcher;
GRANT INSERT ON market.news, market.events TO finbuzz_fetcher;
GRANT UPDATE (symbols) ON market.news TO finbuzz_fetcher;
-- Of prices, figures and the like nothing can be changed or taken away, only added, and the
-- database itself writes when.
GRANT INSERT (source, market, symbol, day, open, high, low, close, volume), UPDATE (replaced_at)
    ON market.prices TO finbuzz_fetcher;
GRANT INSERT (source, market, symbol, kind, ex_day, value), UPDATE (replaced_at)
    ON market.actions TO finbuzz_fetcher;
GRANT INSERT (source, market, subject, name, period, period_end, value, unit, known_on,
    known_on_guessed) ON market.figures TO finbuzz_fetcher;
GRANT INSERT (source, symbol, day, kind, expiry, strike, open, high, low, close, settle, volume,
    open_interest, oi_change, lot_size, spot) ON market.contracts TO finbuzz_fetcher;
