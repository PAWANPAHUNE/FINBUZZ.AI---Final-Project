-- Files the user uploads, and files a run makes. The content is encrypted before it gets here; the
-- key is a file in the data folder. A copy of the database alone does not show the content of a file.
-- It does show its name, kind, size and SHA-256, and what runs worked out from it: holdings, cells
-- that were shown and figures stay in run_steps and runs as plain text, also after the file is
-- deleted. Account numbers are cut to their last four characters before a result is kept.
CREATE TABLE files (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    user_id uuid NOT NULL,
    -- The run that made it. Empty for an upload.
    run_id uuid,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    -- Found from the content, never from the name.
    kind text NOT NULL CHECK (kind IN ('csv', 'xlsx', 'pdf', 'image', 'html', 'text', 'other')),
    size integer NOT NULL CHECK (size > 0),
    sha256 text NOT NULL,
    -- local: never leaves this computer. model: Groq or Claude may read it.
    privacy text NOT NULL DEFAULT 'local' CHECK (privacy IN ('local', 'model')),
    content bytea NOT NULL,
    -- For a locked statement, encrypted like the content. It goes when the file goes.
    password bytea,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX ON files (tenant_id, created_at DESC);
ALTER TABLE files ENABLE ROW LEVEL SECURITY;
ALTER TABLE files FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON files
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
GRANT SELECT, INSERT, DELETE ON files TO finbuzz_app;
GRANT UPDATE (privacy) ON files TO finbuzz_app;

-- A program may read a file and add one it made. Only a person opens one to a model or deletes it.
CREATE FUNCTION guard_files() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF is_a_program() THEN RAISE EXCEPTION 'only a person can change or delete a file'; END IF;
    RETURN COALESCE(NEW, OLD);
END $$;
CREATE TRIGGER guard_files BEFORE UPDATE OR DELETE ON files
    FOR EACH ROW EXECUTE FUNCTION guard_files();
