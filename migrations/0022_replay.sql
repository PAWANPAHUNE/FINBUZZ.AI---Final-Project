-- Part 11: practice on days that have been. A replay is an account of its own kind, so nothing that
-- asks for accounts of the present ('own', 'forward', 'contest') can ever find one.

ALTER TABLE practice_accounts DROP CONSTRAINT practice_accounts_kind_check;
ALTER TABLE practice_accounts ADD CONSTRAINT practice_accounts_kind_check
    CHECK (kind IN ('own', 'forward', 'contest', 'replay'));

-- What a replay is in truth. In a hidden one the other tables hold made-up days, letters for the
-- shares and prices that begin at 100; only this row knows which ones they are.
CREATE TABLE practice_replays (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    account_id uuid NOT NULL,
    -- The real day on whose evening it begins.
    first_day date NOT NULL,
    is_hidden boolean NOT NULL DEFAULT false,
    -- A shown day less a real one. Whole weeks, so a Monday stays a Monday.
    shift_days integer NOT NULL DEFAULT 0 CHECK (shift_days % 7 = 0),
    -- Of a hidden one: letter to {"symbol": .., "name": .., "factor": ..}, factor as an exact text.
    shares jsonb NOT NULL DEFAULT '{}',
    ended_at timestamptz,
    PRIMARY KEY (tenant_id, account_id),
    CHECK (is_hidden OR (shift_days = 0 AND shares = '{}')),
    FOREIGN KEY (tenant_id, account_id) REFERENCES practice_accounts (tenant_id, id)
);

CREATE FUNCTION guard_replay() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF OLD.ended_at IS NOT NULL THEN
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
CREATE TRIGGER guard_replay BEFORE INSERT OR UPDATE ON practice_replays
    FOR EACH ROW EXECUTE FUNCTION guard_replay();

-- A strategy proves itself on days that nobody knows yet, never in a replay.
CREATE FUNCTION no_mandate_in_replay() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM practice_accounts a WHERE a.tenant_id = NEW.tenant_id
               AND a.id = NEW.account_id AND a.kind = 'replay') THEN
        RAISE EXCEPTION 'no strategy gets a mandate for a replay';
    END IF;
    RETURN NEW;
END $$;
-- Triggers go by their name: this one speaks before `guard_mandate`.
CREATE TRIGGER a_mandate_is_of_the_present BEFORE INSERT ON practice_mandates
    FOR EACH ROW EXECUTE FUNCTION no_mandate_in_replay();

ALTER TABLE practice_replays ENABLE ROW LEVEL SECURITY;
ALTER TABLE practice_replays FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON practice_replays USING (tenant_id = current_tenant())
    WITH CHECK (tenant_id = current_tenant());
-- The web app needs none of it: what is hidden stays with the worker until it is told.
GRANT SELECT, INSERT ON practice_replays TO finbuzz_worker;
GRANT UPDATE (ended_at) ON practice_replays TO finbuzz_worker;
