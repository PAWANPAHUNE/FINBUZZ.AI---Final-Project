-- A day on which a job ran may have lost its run since.
ALTER TABLE schedule_days DROP CONSTRAINT schedule_days_check;
ALTER TABLE schedule_days ADD CHECK (status = 'ran' OR run_id IS NULL);

-- A person may delete what a run found, with everything below it. No program may.
-- What was saved elsewhere stays: the journal, portfolios, limits, notes and the log of who did what.
CREATE FUNCTION auth.forget_runs(p_runs uuid[]) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    space uuid := current_tenant();
    gone uuid[];
BEGIN
    IF is_a_program() THEN RAISE EXCEPTION 'only a person can delete a run'; END IF;
    -- An exam or an improvement cycle stays: the models and instructions in use rest on it.
    WITH RECURSIVE below (id) AS (
        SELECT id FROM runs WHERE tenant_id = space AND id = ANY(p_runs)
            AND kind IN ('ask', 'service', 'gym', 'workflow')
        UNION SELECT r.id FROM runs r JOIN below b ON r.parent_id = b.id WHERE r.tenant_id = space)
    SELECT COALESCE(array_agg(id), '{}') INTO gone FROM below;
    PERFORM 1 FROM runs WHERE id = ANY(gone) FOR UPDATE;
    -- A run above that goes on later looks for what those below it found.
    IF EXISTS (
        WITH RECURSIVE around (id) AS (
            SELECT unnest(gone)
            UNION SELECT r.parent_id FROM runs r JOIN around a ON r.id = a.id
                WHERE r.tenant_id = space AND r.parent_id IS NOT NULL)
        SELECT 1 FROM runs WHERE id IN (SELECT id FROM around)
            AND status IN ('queued', 'running', 'paused')
    ) THEN
        RAISE EXCEPTION 'a run that is open cannot be deleted' USING ERRCODE = 'object_in_use';
    END IF;
    UPDATE skills SET run_id = NULL WHERE tenant_id = space AND run_id = ANY(gone);
    UPDATE risk_switch SET approval_id = NULL WHERE tenant_id = space AND approval_id IN
        (SELECT id FROM approvals WHERE tenant_id = space AND run_id = ANY(gone));
    UPDATE portfolio_versions SET approval_id = NULL WHERE tenant_id = space AND approval_id IN
        (SELECT id FROM approvals WHERE tenant_id = space AND run_id = ANY(gone));
    -- A strategy trades only while the yes to it is there, so that one stays without its run.
    UPDATE approvals SET run_id = NULL WHERE tenant_id = space AND run_id = ANY(gone)
        AND id IN (SELECT approval_id FROM practice_mandates WHERE tenant_id = space
                   UNION SELECT approval_id FROM practice_tickets WHERE tenant_id = space);
    -- The day of a job stays taken, or the job would run once more for it.
    UPDATE schedule_days SET run_id = NULL WHERE tenant_id = space AND run_id = ANY(gone);
    DELETE FROM runs WHERE tenant_id = space AND id = ANY(gone);
    RETURN cardinality(gone);
END $$;

-- The rules of 0004, and one more: a question that was answered may outlive its run.
CREATE OR REPLACE FUNCTION guard_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'waiting' THEN RAISE EXCEPTION 'an approval starts as waiting'; END IF;
        RETURN NEW;
    END IF;
    IF NEW.run_id IS NULL AND OLD.run_id IS NOT NULL AND NOT is_a_program()
        AND to_jsonb(NEW) - 'run_id' = to_jsonb(OLD) - 'run_id' THEN
        RETURN NEW;
    END IF;
    IF OLD.status = 'waiting' AND NEW.status IN ('approved', 'refused') THEN
        IF is_a_program() THEN RAISE EXCEPTION 'only a person can approve'; END IF;
        IF OLD.expires_at <= now() THEN RAISE EXCEPTION 'this request is too old'; END IF;
        RETURN NEW;
    END IF;
    IF OLD.status = 'approved' AND NEW.status = 'used' AND OLD.expires_at > now() THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'an approval cannot go from % to %', OLD.status, NEW.status;
END $$;

-- The holdings that came into the journal from a file, as long as nothing was added to them since.
CREATE FUNCTION untouched_holdings(p_file uuid) RETURNS SETOF uuid LANGUAGE sql STABLE AS
$$ SELECT t.id FROM theses t WHERE t.tenant_id = current_tenant() AND t.kind = 'holding'
       AND t.about ->> 'source' = 'file ' || p_file
       AND NOT EXISTS (SELECT 1 FROM thesis_events e WHERE e.tenant_id = t.tenant_id
           AND e.thesis_id = t.id
           AND (e.kind NOT IN ('made', 'opened', 'measured') OR e.replaces IS NOT NULL)) $$;
CREATE FUNCTION auth.forget_holdings(p_file uuid) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE gone integer;
BEGIN
    IF is_a_program() THEN RAISE EXCEPTION 'only a person can delete holdings'; END IF;
    DELETE FROM theses WHERE tenant_id = current_tenant()
        AND id IN (SELECT untouched_holdings(p_file));
    GET DIAGNOSTICS gone = ROW_COUNT;
    RETURN gone;
END $$;
REVOKE ALL ON FUNCTION auth.forget_runs(uuid[]), auth.forget_holdings(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.forget_runs(uuid[]), auth.forget_holdings(uuid) TO finbuzz_app;
