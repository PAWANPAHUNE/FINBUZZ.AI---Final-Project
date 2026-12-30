-- Part 2: runs, every step of a run, prompts, exams, provider limits, lessons and changes.

DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'finbuzz_worker') THEN
        CREATE ROLE finbuzz_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END $$;
GRANT finbuzz_app TO finbuzz_worker;

-- The founder sees output that others may not until it is legally cleared (regulatory-gates.md).
ALTER TABLE auth.users ADD COLUMN user_class text NOT NULL DEFAULT 'tester'
    CHECK (user_class IN ('founder', 'tester'));
CREATE UNIQUE INDEX one_founder ON auth.users (user_class) WHERE user_class = 'founder';
UPDATE auth.users SET user_class = 'founder'
WHERE id = (SELECT id FROM auth.users ORDER BY created_at LIMIT 1);

DROP FUNCTION auth.read_session(bytea);
CREATE FUNCTION auth.read_session(p_token_hash bytea)
RETURNS TABLE (user_id uuid, tenant_id uuid, email text, user_class text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = auth, pg_temp AS
$$ SELECT u.id, u.tenant_id, u.email, u.user_class
   FROM sessions s JOIN users u ON u.id = s.user_id
   WHERE s.token_hash = p_token_hash AND s.expires_at > now() $$;

CREATE TABLE runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    user_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('ask', 'exam', 'improve')),
    title text NOT NULL CHECK (length(title) <= 4000),
    input jsonb NOT NULL DEFAULT '{}',
    privacy text NOT NULL CHECK (privacy IN ('public', 'personal')),
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'paused', 'done', 'failed', 'cancelled')),
    reason_code text NOT NULL DEFAULT '',
    reason text NOT NULL DEFAULT '',
    resume_at timestamptz,
    wanted text CHECK (wanted IN ('resume', 'cancel')),
    progress text NOT NULL DEFAULT '',
    partial text NOT NULL DEFAULT '',
    result jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
CREATE INDEX ON runs (tenant_id, created_at DESC);
CREATE INDEX ON runs (created_at) WHERE status = 'queued' OR wanted IS NOT NULL;

-- One row for each thing a run did. A finished step is never repeated, changed or removed.
CREATE TABLE run_steps (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    key text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('model', 'tool', 'check', 'failure')),
    name text NOT NULL,
    request jsonb NOT NULL DEFAULT '{}',
    response jsonb NOT NULL DEFAULT '{}',
    ms integer NOT NULL DEFAULT 0,
    at timestamptz NOT NULL DEFAULT now(),
    -- Model steps only.
    task_class text,
    provider text,
    prompt_name text,
    prompt_digest text,
    qualified boolean,
    input_tokens integer NOT NULL DEFAULT 0,
    cached_tokens integer NOT NULL DEFAULT 0,
    output_tokens integer NOT NULL DEFAULT 0,
    first_token_ms integer,
    basis text CHECK (basis IN ('free', 'plan', 'paid')),
    charged_usd numeric(12, 6) NOT NULL DEFAULT 0,
    list_price_usd numeric(12, 6) NOT NULL DEFAULT 0,
    UNIQUE (run_id, key)
);
CREATE INDEX ON run_steps (tenant_id, at DESC);

CREATE TABLE prompts (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    name text NOT NULL,
    digest text NOT NULL,
    text text NOT NULL,
    source text NOT NULL CHECK (source IN ('finbuzz', 'improvement')),
    run_id uuid REFERENCES runs ON DELETE SET NULL,
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, name, digest)
);
CREATE TABLE active_prompts (
    tenant_id uuid NOT NULL,
    name text NOT NULL,
    digest text NOT NULL,
    PRIMARY KEY (tenant_id, name),
    FOREIGN KEY (tenant_id, name, digest) REFERENCES prompts ON DELETE CASCADE
);

CREATE TABLE exam_results (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    provider text NOT NULL,
    model text NOT NULL,
    task_class text NOT NULL,
    exam text NOT NULL,
    passed boolean NOT NULL,
    scores jsonb NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, provider, model, task_class)
);

CREATE TABLE lessons (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    domain text NOT NULL,
    task text NOT NULL,
    cue text NOT NULL,
    lesson text NOT NULL,
    evidence text NOT NULL,
    edits text NOT NULL DEFAULT '',
    harness jsonb NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, task)
);

CREATE TABLE changes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    task text NOT NULL,
    prompt_name text NOT NULL,
    old_digest text NOT NULL,
    new_digest text NOT NULL,
    why text NOT NULL,
    lessons_used uuid[] NOT NULL DEFAULT '{}',
    scores jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('adopted', 'rejected', 'undone')),
    verdict text NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, task)
);

DO $$ DECLARE name text; BEGIN
    FOREACH name IN ARRAY ARRAY['runs', 'run_steps', 'prompts', 'active_prompts', 'exam_results',
                                'lessons', 'changes'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY own_space ON %I USING (tenant_id = current_tenant()) '
                       'WITH CHECK (tenant_id = current_tenant())', name);
    END LOOP;
END $$;

-- What each provider last told us about its limits. Shared, because limits are per account.
-- It holds no question, answer or user.
CREATE TABLE provider_state (
    provider text NOT NULL,
    model text NOT NULL,
    failures integer NOT NULL DEFAULT 0,
    rests_until timestamptz,
    requests_left integer,
    requests_limit integer,
    tokens_left integer,
    tokens_limit integer,
    tokens_reset_at timestamptz,
    detail jsonb NOT NULL DEFAULT '{}',
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (provider, model)
);
CREATE TABLE worker_beat (one boolean PRIMARY KEY DEFAULT true CHECK (one), at timestamptz NOT NULL);

-- Hands new and changed runs to the worker, one worker at a time for each run.
CREATE FUNCTION auth.take_runs()
RETURNS TABLE (id uuid, tenant_id uuid, kind text, action text)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS
$$ INSERT INTO worker_beat VALUES (true, now()) ON CONFLICT (one) DO UPDATE SET at = now();
   WITH mine AS (
       SELECT r.id, coalesce(r.wanted, 'start') AS action FROM runs r
       WHERE r.status = 'queued' OR r.wanted IS NOT NULL
       ORDER BY r.created_at FOR UPDATE SKIP LOCKED LIMIT 20)
   UPDATE runs r SET wanted = NULL,
       status = CASE WHEN mine.action = 'cancel' THEN 'cancelled' ELSE 'running' END,
       finished_at = CASE WHEN mine.action = 'cancel' THEN now() END
   FROM mine WHERE r.id = mine.id
   RETURNING r.id, r.tenant_id, r.kind, mine.action $$;

REVOKE ALL ON FUNCTION auth.take_runs(), auth.read_session(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.read_session(bytea) TO finbuzz_app;
GRANT EXECUTE ON FUNCTION auth.take_runs() TO finbuzz_worker;

-- The web app may ask for a run and steer it. Only the worker may record what a run did.
GRANT SELECT, INSERT ON runs TO finbuzz_app;
GRANT UPDATE (wanted) ON runs TO finbuzz_app;
GRANT SELECT ON run_steps, prompts, active_prompts, exam_results, lessons, changes, provider_state,
    worker_beat TO finbuzz_app;
GRANT INSERT, UPDATE, DELETE ON active_prompts TO finbuzz_app;
GRANT UPDATE (status, verdict) ON changes TO finbuzz_app;
GRANT UPDATE ON runs TO finbuzz_worker;
GRANT INSERT ON run_steps, prompts, exam_results, lessons, changes TO finbuzz_worker;
GRANT INSERT, UPDATE ON provider_state TO finbuzz_worker;
