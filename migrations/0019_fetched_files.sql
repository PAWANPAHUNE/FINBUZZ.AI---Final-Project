-- Finbuzz fetches NSE's daily files itself since 26 December 2026.

-- The packet names the day of a notice and no time. False: `published_at` is the day's last moment.
ALTER TABLE market.news ADD COLUMN timed boolean NOT NULL DEFAULT true;
-- Who wrote a headline that a search only passes on.
ALTER TABLE market.news ADD COLUMN publisher text NOT NULL DEFAULT '';

-- Older packets are read after newer ones, so a date may turn out to have been known earlier.
GRANT UPDATE (known_on) ON market.events TO finbuzz_fetcher;

-- A day of futures and options is some ten megabytes. When the table is larger than a gigabyte,
-- days older than the chosen period go, but only those Finbuzz fetched and can fetch again.
CREATE FUNCTION market.clear_contracts(p_days integer, p_most bigint DEFAULT 1073741824)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = market, pg_temp AS $$
DECLARE cleared integer := 0;
BEGIN
    IF p_days < 10 THEN RAISE EXCEPTION 'at least ten days are kept'; END IF;
    IF pg_total_relation_size('market.contracts') > p_most THEN
        DELETE FROM contracts c WHERE c.source = 'nse_files' AND c.day < current_date - p_days
            AND EXISTS (SELECT FROM requests r WHERE r.source = 'nse_files' AND r.dataset = 'file'
                AND r.key = 'contracts' AND r.start_day = c.day AND r.status = 'done');
        GET DIAGNOSTICS cleared = ROW_COUNT;
    END IF;
    RETURN cleared;
END $$;
-- What came of the files of one day. They are the same for everybody and tell nothing of a user.
CREATE FUNCTION market.files_of(p_day date) RETURNS SETOF market.requests
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = market, pg_temp AS
$$ SELECT DISTINCT ON (key) * FROM requests WHERE source = 'nse_files' AND dataset = 'file'
   AND key <> 'today' AND start_day = p_day AND done_at IS NOT NULL
   ORDER BY key, status = 'done' DESC, done_at DESC $$;
REVOKE ALL ON FUNCTION market.files_of(date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION market.files_of(date) TO finbuzz_app;
REVOKE ALL ON FUNCTION market.clear_contracts(integer, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION market.clear_contracts(integer, bigint) TO finbuzz_fetcher;
