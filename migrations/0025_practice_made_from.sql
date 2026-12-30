-- A practice account is filled at prices, so each of its records keeps their sources, as 0019 does
-- it for the journal: an account filled at prices that no model may see stays closed as a whole.
-- The account and its mandates too: a workflow may put a figure of a closed file into them.
-- Records from before never said what they rest on, so they are closed to every model.
DO $$
DECLARE
    name text;
    before jsonb := jsonb_build_array(jsonb_build_object(
        'provider', 'the sources of these days', 'dataset', 'closing prices',
        'licence_id', 'practice', 'retrieved_at', now(),
        'rights', jsonb_build_object('store', true, 'display_owner', true, 'derive', true,
                                     'paper_trading', true)));
BEGIN
    FOREACH name IN ARRAY ARRAY['practice_accounts', 'practice_mandates', 'practice_orders',
                                'practice_fills', 'practice_cash', 'practice_actions',
                                'practice_days', 'practice_tickets'] LOOP
        -- As a default and not by an UPDATE: these records are only ever added to.
        EXECUTE format('ALTER TABLE %I ADD COLUMN made_from jsonb NOT NULL DEFAULT %L',
                       name, before);
        EXECUTE format('ALTER TABLE %I ALTER COLUMN made_from SET DEFAULT ''[]''', name);
        EXECUTE format('CREATE TRIGGER keep_made_from BEFORE INSERT OR UPDATE ON %I '
                       'FOR EACH ROW EXECUTE FUNCTION keep_made_from()', name);
    END LOOP;
END $$;

-- An order is written again on each day it waits, and each day read its prices anew. The rule of a
-- source counts and not every time it was read, so a row names it once, with the newest time.
CREATE OR REPLACE FUNCTION keep_made_from() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    SELECT COALESCE(jsonb_agg(one), '[]') INTO NEW.made_from FROM (
        SELECT DISTINCT ON (one - 'retrieved_at' - 'hash') one
        FROM jsonb_array_elements(NEW.made_from || made_from_now()) one
        ORDER BY one - 'retrieved_at' - 'hash', one ->> 'retrieved_at' DESC) newest;
    RETURN NEW;
END $$;
