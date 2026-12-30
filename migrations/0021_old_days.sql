-- Every Indian share on every day since 2016, from the old files of the exchange.

-- One line of paper: a symbol together with an ISIN. A share over time can be several of these.
CREATE TABLE market.papers (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    symbol text NOT NULL,
    isin text NOT NULL,
    kind text NOT NULL,
    first_day date NOT NULL,
    last_day date NOT NULL,
    UNIQUE (symbol, isin)
);
CREATE INDEX ON market.papers (isin);

-- Six million rows, so in as little room as they need: prices in paise, the wide column first.
CREATE TABLE market.old_prices (
    volume bigint NOT NULL,
    paper integer NOT NULL,
    day date NOT NULL,
    open integer NOT NULL,
    high integer NOT NULL,
    low integer NOT NULL,
    close integer NOT NULL,
    -- What was traded that day, in rupees.
    value real NOT NULL,
    PRIMARY KEY (paper, day)
);

-- What came of each old file. Never cleared, so a day that is here is never asked for again.
CREATE TABLE market.old_files (
    what text NOT NULL CHECK (what IN ('prices', 'actions')),
    day date NOT NULL,
    status text NOT NULL CHECK (status IN ('read', 'absent', 'refused')),
    tries smallint NOT NULL DEFAULT 1,
    rows integer NOT NULL DEFAULT 0,
    reason text NOT NULL DEFAULT '',
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (what, day)
);
-- Why the pass stopped by itself. It goes on when a person starts it again after that.
CREATE TABLE market.old_stop (
    one boolean PRIMARY KEY DEFAULT true CHECK (one),
    at timestamptz NOT NULL DEFAULT now(),
    why text NOT NULL
);

-- Since when the founder has a source switched on. None: it is off.
CREATE FUNCTION market.switched_since(p_source text) RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT max(s.at) FROM public.settings s JOIN auth.users u ON u.tenant_id = s.tenant_id
   WHERE u.user_class = 'founder' AND s.name = 'use:' || p_source AND s.value = 'true'::jsonb $$;
REVOKE ALL ON FUNCTION market.switched_since(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION market.switched_since(text) TO finbuzz_app, finbuzz_fetcher;

GRANT SELECT ON market.papers, market.old_prices, market.old_files, market.old_stop
    TO finbuzz_app, finbuzz_fetcher;
GRANT INSERT, UPDATE ON market.papers, market.old_prices, market.old_files, market.old_stop
    TO finbuzz_fetcher;
