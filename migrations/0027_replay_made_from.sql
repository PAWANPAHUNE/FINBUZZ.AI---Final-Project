-- What a hidden replay is in truth has prices in it (`factor`), so the row keeps their sources, as
-- 0025 does it for the other records of a practice account. The rows from before are closed.
DO $$
BEGIN
    EXECUTE format('ALTER TABLE practice_replays ADD COLUMN made_from jsonb NOT NULL DEFAULT %L',
        jsonb_build_array(jsonb_build_object(
            'provider', 'the sources of these days', 'dataset', 'closing prices',
            'licence_id', 'practice', 'retrieved_at', now(),
            'rights', jsonb_build_object('store', true, 'display_owner', true, 'derive', true,
                                         'paper_trading', true))));
END $$;
ALTER TABLE practice_replays ALTER COLUMN made_from SET DEFAULT '[]';
CREATE TRIGGER keep_made_from BEFORE INSERT OR UPDATE ON practice_replays
    FOR EACH ROW EXECUTE FUNCTION keep_made_from();

-- One that ended stays so, but the rule of a file that it rests on may still change.
CREATE OR REPLACE FUNCTION guard_replay() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF OLD.ended_at IS NOT NULL
            AND to_jsonb(NEW) - 'made_from' <> to_jsonb(OLD) - 'made_from' THEN
            RAISE EXCEPTION 'a replay that ended stays so';
        END IF;
        RETURN NEW;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM practice_accounts a WHERE a.tenant_id = NEW.tenant_id
                   AND a.id = NEW.account_id AND a.kind = 'replay') THEN
        RAISE EXCEPTION 'only an account of the kind replay goes through days of the past';
    END IF;
    RETURN NEW;
END $$;
