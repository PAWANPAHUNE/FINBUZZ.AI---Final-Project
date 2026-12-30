-- Sign-in data lives in "auth", which the app can reach only through the functions below.
-- Everything a user owns lives in "public" behind row-level security.

DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'finbuzz_app') THEN
        CREATE ROLE finbuzz_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END $$;

CREATE SCHEMA auth;

CREATE TABLE auth.tenants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE auth.users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    email text NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE auth.sessions (
    token_hash bytea PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES auth.users ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);

CREATE TABLE auth.sign_in_attempts (
    email text NOT NULL,
    failed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON auth.sign_in_attempts (email, failed_at);

CREATE FUNCTION auth.find_user(p_email text)
RETURNS TABLE (user_id uuid, tenant_id uuid, password_hash text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = auth, pg_temp AS
$$ SELECT u.id, u.tenant_id, u.password_hash FROM users u WHERE u.email = lower(p_email) $$;

-- Locked for p_window after the last wrong try, once p_max wrong tries fall within p_window of it.
-- The advisory lock makes tries for one email take turns, so many at once cannot slip through.
CREATE FUNCTION auth.is_locked(p_email text, p_max int, p_window interval) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = auth, pg_temp AS
$$ SELECT pg_advisory_xact_lock(hashtextextended(lower(p_email), 0));
   WITH mine AS (SELECT failed_at, max(failed_at) OVER () AS last
                 FROM sign_in_attempts WHERE email = lower(p_email))
   SELECT count(*) >= p_max FROM mine
   WHERE last > now() - p_window AND failed_at > last - p_window $$;

CREATE FUNCTION auth.record_failure(p_email text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = auth, pg_temp AS
$$ DELETE FROM sign_in_attempts WHERE failed_at < now() - interval '1 day';
   INSERT INTO sign_in_attempts (email) VALUES (lower(p_email)) $$;

CREATE FUNCTION auth.open_session(p_user uuid, p_token_hash bytea, p_life interval) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = auth, pg_temp AS
$$ DELETE FROM sessions WHERE expires_at < now();
   INSERT INTO sessions VALUES (p_token_hash, p_user, now() + p_life) $$;

CREATE FUNCTION auth.read_session(p_token_hash bytea)
RETURNS TABLE (user_id uuid, tenant_id uuid, email text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = auth, pg_temp AS
$$ SELECT u.id, u.tenant_id, u.email FROM sessions s JOIN users u ON u.id = s.user_id
   WHERE s.token_hash = p_token_hash AND s.expires_at > now() $$;

CREATE FUNCTION auth.close_session(p_token_hash bytea) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = auth, pg_temp AS
$$ DELETE FROM sessions WHERE token_hash = p_token_hash $$;

-- The space of the signed-in user, set for one transaction at a time. Empty means no space.
CREATE FUNCTION public.current_tenant() RETURNS uuid
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;

CREATE TABLE item_notes (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    item_key text NOT NULL,
    note text NOT NULL DEFAULT '' CHECK (length(note) <= 5000),
    starred boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, item_key)
);

CREATE TABLE audit_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    user_id uuid NOT NULL,
    action text NOT NULL,
    subject text NOT NULL DEFAULT '',
    at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON audit_log (tenant_id, id DESC);

ALTER TABLE item_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE item_notes FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON item_notes
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());

ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON audit_log
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA auth FROM PUBLIC;
GRANT USAGE ON SCHEMA auth, public TO finbuzz_app;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA auth TO finbuzz_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON item_notes TO finbuzz_app;
GRANT SELECT, INSERT ON audit_log TO finbuzz_app;
