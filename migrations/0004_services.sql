-- Every kind of work the later parts add. `ref` names the capability, workflow or job.
ALTER TABLE runs DROP CONSTRAINT runs_kind_check;
ALTER TABLE runs ADD CONSTRAINT runs_kind_check
    CHECK (kind IN ('ask', 'exam', 'improve', 'service', 'gym', 'workflow'));
ALTER TABLE runs ADD COLUMN ref text NOT NULL DEFAULT '';
-- The run that started this one: a workflow, the Gym or a schedule. Always of the same user space.
ALTER TABLE runs ADD UNIQUE (tenant_id, id);
ALTER TABLE runs ADD COLUMN parent_id uuid;
ALTER TABLE runs ADD FOREIGN KEY (tenant_id, parent_id) REFERENCES runs (tenant_id, id)
    ON DELETE CASCADE;
CREATE INDEX ON runs (tenant_id, ref, created_at DESC) WHERE ref <> '';
CREATE INDEX ON runs (parent_id) WHERE parent_id IS NOT NULL;
-- The worker starts such runs on behalf of the user who owns the first one.
GRANT INSERT ON audit_log TO finbuzz_worker;

-- The programs that work in the background. The session's own user: SET ROLE cannot hide it.
CREATE FUNCTION is_a_program() RETURNS boolean LANGUAGE sql STABLE AS
$$ SELECT session_user IN ('finbuzz_worker', 'finbuzz_fetcher') $$;

-- Whoever can open a session can click "approve" as that person.
CREATE OR REPLACE FUNCTION auth.open_session(p_user uuid, p_token_hash bytea, p_life interval)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = auth, pg_temp AS $$
BEGIN
    IF public.is_a_program() THEN RAISE EXCEPTION 'only a person can sign in'; END IF;
    DELETE FROM sessions WHERE expires_at < now();
    INSERT INTO sessions VALUES (p_token_hash, p_user, now() + p_life);
END $$;

-- "You may do exactly this, once, until then." Made only by a person, in the web app.
CREATE TABLE approvals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    run_id uuid REFERENCES runs ON DELETE CASCADE,
    action text NOT NULL,
    -- What will happen, in words, and the exact values it covers.
    says text NOT NULL,
    given jsonb NOT NULL,
    given_hash text NOT NULL,
    status text NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'approved', 'refused', 'used')),
    asked_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    decided_at timestamptz,
    decided_by uuid
);
CREATE INDEX ON approvals (tenant_id, status, asked_at DESC);
ALTER TABLE approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE approvals FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON approvals
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
GRANT SELECT, INSERT ON approvals TO finbuzz_app;
-- Only the web app, on a click, may decide. The worker can only ask, and use up a yes.
GRANT UPDATE (status, decided_at, decided_by) ON approvals TO finbuzz_app;

CREATE FUNCTION guard_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'waiting' THEN RAISE EXCEPTION 'an approval starts as waiting'; END IF;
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
CREATE TRIGGER guard_approval BEFORE INSERT OR UPDATE ON approvals
    FOR EACH ROW EXECUTE FUNCTION guard_approval();

-- The founder's own switches, such as "this source may be sent to a hosted model".
CREATE TABLE settings (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    name text NOT NULL CHECK (length(name) <= 100),
    value jsonb NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, name)
);
ALTER TABLE settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE settings FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON settings
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
GRANT SELECT, INSERT, UPDATE, DELETE ON settings TO finbuzz_app;
-- The worker is a member of finbuzz_app, so it could write these too. This stops it.
CREATE FUNCTION only_a_person() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF is_a_program() THEN RAISE EXCEPTION 'only a person can change this'; END IF;
    RETURN COALESCE(NEW, OLD);
END $$;
CREATE TRIGGER only_a_person BEFORE INSERT OR UPDATE OR DELETE ON settings
    FOR EACH ROW EXECUTE FUNCTION only_a_person();
