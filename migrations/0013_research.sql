-- Part 9: research. Saved filings live in `documents` and `chunks` (0005).

-- The text of a filing is copied out of its file. When its owner closes the file to models, every
-- copy of that text and every note made from it closes too. Opening the file again does not open
-- them: they may hold a text that came in under stricter terms.
CREATE FUNCTION auth.close_copies() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE copies uuid[];
BEGIN
    IF NEW.privacy <> 'local' OR OLD.privacy = 'local' THEN RETURN NEW; END IF;
    SELECT array_agg(id) INTO copies FROM documents
    WHERE tenant_id = NEW.tenant_id AND text_hash IN (
        SELECT text_hash FROM documents
        WHERE tenant_id = NEW.tenant_id AND source ->> 'hash' = NEW.sha256);
    IF copies IS NULL THEN RETURN NEW; END IF;
    UPDATE documents SET ai_process = false,
        source = jsonb_set(source, '{rights,ai_process}', 'false')
    WHERE tenant_id = NEW.tenant_id AND id = ANY(copies);
    WITH RECURSIVE made (id) AS (
        SELECT memory_id FROM memory_origins
        WHERE tenant_id = NEW.tenant_id AND from_document = ANY(copies)
        UNION SELECT o.memory_id FROM made JOIN memory_origins o ON o.from_memory = made.id
        WHERE o.tenant_id = NEW.tenant_id)
    UPDATE memory_versions SET ai_process = false
    WHERE tenant_id = NEW.tenant_id AND memory_id IN (SELECT id FROM made);
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION auth.close_copies() FROM PUBLIC;
CREATE TRIGGER close_copies AFTER UPDATE OF privacy ON files
    FOR EACH ROW EXECUTE FUNCTION auth.close_copies();

-- What management said it would do, in its own words, with the page. It goes with its filing.
CREATE TABLE promises (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    id uuid NOT NULL,
    document_id uuid NOT NULL,
    symbol text NOT NULL,
    market text NOT NULL,
    page integer,
    section text NOT NULL DEFAULT '',
    -- A model wrote `says`. `quote` was found on the page by code.
    says text NOT NULL CHECK (length(says) BETWEEN 1 AND 1000),
    quote text NOT NULL CHECK (length(quote) BETWEEN 1 AND 2000),
    due_on date,
    -- Read from the quote by code: the measure, what kind of target, and its amount.
    measure text NOT NULL DEFAULT '',
    aim text NOT NULL DEFAULT '' CHECK (aim IN ('', 'level', 'growth', 'margin')),
    at_most boolean NOT NULL DEFAULT false,
    target numeric,
    step numeric,
    made_at timestamptz NOT NULL DEFAULT now(),
    -- What you decided about it. Empty: nothing yet.
    verdict text NOT NULL DEFAULT '' CHECK (verdict IN ('', 'kept', 'partly', 'broken', 'dropped')),
    verdict_why text NOT NULL DEFAULT '' CHECK (length(verdict_why) <= 1000),
    verdict_on date,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, document_id) REFERENCES documents ON DELETE CASCADE
);
CREATE INDEX ON promises (tenant_id, symbol);

-- Setups you kept on their day, with what the original screen said about them then. What came after
-- is worked out from prices each time, so a later split or a corrected price cannot spoil it.
CREATE TABLE setups (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    pattern text NOT NULL CHECK (pattern IN ('momentum burst', 'contraction')),
    symbol text NOT NULL CHECK (length(symbol) BETWEEN 1 AND 40),
    market text NOT NULL CHECK (market IN ('IN', 'US')),
    setup_day date NOT NULL,
    facts jsonb NOT NULL,
    -- Where the facts come from, with their rights.
    sources jsonb NOT NULL,
    -- Your own words, written before the next session opened. They are never changed afterwards.
    decision text NOT NULL DEFAULT '' CHECK (decision IN ('', 'enter', 'wait', 'pass')),
    why text NOT NULL DEFAULT '' CHECK (length(why) <= 200),
    market_allows boolean,
    kept_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, pattern, market, symbol, setup_day),
    CHECK (decision = '' OR (why <> '' AND market_allows IS NOT NULL))
);

-- Blind practice: a sample of your own decisions, decided again before you see what came of them.
CREATE TABLE practices (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    id uuid NOT NULL,
    market text NOT NULL CHECK (market IN ('IN', 'US')),
    -- The chosen setups in the order they are shown, and those you had met in an earlier practice.
    cases uuid[] NOT NULL CHECK (cardinality(cases) > 0),
    seen uuid[] NOT NULL DEFAULT '{}',
    out_of integer NOT NULL,
    seed bigint NOT NULL,
    made_at timestamptz NOT NULL DEFAULT now(),
    answers jsonb,
    answered_at timestamptz,
    given_up text NOT NULL DEFAULT '' CHECK (length(given_up) <= 200),
    PRIMARY KEY (tenant_id, id),
    CHECK (answers IS NULL OR given_up = '')
);
-- One at a time, so that nobody starts another because this one looks hard.
CREATE UNIQUE INDEX one_open_practice ON practices (tenant_id, market)
    WHERE answers IS NULL AND given_up = '';

-- Public issues you follow, and past ones to compare with.
CREATE TABLE issues (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    id uuid NOT NULL,
    company text NOT NULL CHECK (length(company) BETWEEN 2 AND 120),
    symbol text NOT NULL DEFAULT '' CHECK (length(symbol) <= 40),
    board text NOT NULL DEFAULT '' CHECK (board IN ('', 'main', 'small')),
    made_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, id)
);
CREATE UNIQUE INDEX ON issues (tenant_id, lower(company));

-- Every figure of an issue with the place it was read. A newer one never replaces an older one, so
-- a look at an earlier day sees what was known then.
CREATE TABLE issue_facts (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    id uuid NOT NULL,
    issue_id uuid NOT NULL,
    what text NOT NULL CHECK (length(what) BETWEEN 1 AND 200),
    value text NOT NULL CHECK (length(value) BETWEEN 1 AND 60),
    -- In your own words, or the title of the document with section and page.
    place text NOT NULL CHECK (length(place) BETWEEN 1 AND 400),
    quote text NOT NULL DEFAULT '' CHECK (length(quote) <= 600),
    document_id uuid,
    known_on date NOT NULL,
    saved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, issue_id) REFERENCES issues ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, document_id) REFERENCES documents ON DELETE CASCADE
);
CREATE INDEX ON issue_facts (tenant_id, issue_id, what, known_on);

DO $$ DECLARE name text; BEGIN
    FOREACH name IN ARRAY ARRAY['promises', 'setups', 'practices', 'issues', 'issue_facts'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY own_space ON %I USING (tenant_id = current_tenant()) '
                       'WITH CHECK (tenant_id = current_tenant())', name);
        EXECUTE format('GRANT SELECT ON %I TO finbuzz_app', name);
        EXECUTE format('GRANT INSERT, DELETE ON %I TO finbuzz_worker', name);
    END LOOP;
END $$;
GRANT UPDATE (verdict, verdict_why, verdict_on) ON promises TO finbuzz_worker;
GRANT UPDATE (answers, answered_at, given_up) ON practices TO finbuzz_worker;
GRANT UPDATE (symbol, board) ON issues TO finbuzz_worker;

-- Prices of each five minutes, only the last whole answer of a source for a share.
CREATE TABLE market.slots (
    source text NOT NULL,
    market text NOT NULL,
    symbol text NOT NULL,
    start timestamptz NOT NULL,
    open double precision NOT NULL,
    high double precision NOT NULL,
    low double precision NOT NULL,
    close double precision NOT NULL,
    volume double precision NOT NULL,
    PRIMARY KEY (source, market, symbol, start)
);
GRANT SELECT ON market.slots TO finbuzz_app;
GRANT SELECT, INSERT, DELETE ON market.slots TO finbuzz_fetcher;
