-- Part 6: skills with versions and quarantine, and marks on answers.

-- One row for each version. A text is never changed: a change is a new version.
CREATE TABLE skills (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    name text NOT NULL CHECK (name ~ '^[a-z0-9][a-z0-9-]{1,62}$'),
    version integer NOT NULL CHECK (version > 0),
    -- overlay: what changes for India in an original skill, which itself stays as it is.
    origin text NOT NULL CHECK (origin IN ('made', 'imported', 'overlay')),
    line text NOT NULL CHECK (length(line) BETWEEN 1 AND 300),
    body text NOT NULL CHECK (length(body) BETWEEN 1 AND 60000),
    -- Further files, path to text. Code among them runs only in the closed box.
    files jsonb NOT NULL DEFAULT '{}',
    hash text NOT NULL,
    state text NOT NULL DEFAULT 'quarantine'
        CHECK (state IN ('quarantine', 'released', 'refused')),
    run_id uuid,
    warnings jsonb NOT NULL DEFAULT '[]',
    -- What the last test against "no skill" showed. Written by the worker. A drafted skill needs
    -- a good one before you can release it.
    test jsonb,
    at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz,
    PRIMARY KEY (tenant_id, name, version),
    FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id)
);
-- Which version is in use. Undo points it to an earlier one, or removes it.
CREATE TABLE skills_in_use (
    tenant_id uuid NOT NULL,
    name text NOT NULL,
    version integer NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, name),
    FOREIGN KEY (tenant_id, name, version) REFERENCES skills ON DELETE CASCADE
);

CREATE FUNCTION guard_skill() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.state <> 'quarantine' OR NEW.decided_at IS NOT NULL THEN
            RAISE EXCEPTION 'a skill starts in quarantine';
        END IF;
        RETURN NEW;
    END IF;
    IF (NEW.name, NEW.version, NEW.origin, NEW.line, NEW.body, NEW.files, NEW.hash)
        IS DISTINCT FROM (OLD.name, OLD.version, OLD.origin, OLD.line, OLD.body, OLD.files, OLD.hash)
    THEN RAISE EXCEPTION 'a version of a skill is never changed'; END IF;
    IF NEW.state <> OLD.state AND is_a_program() THEN
        RAISE EXCEPTION 'only a person can release a skill';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_skill BEFORE INSERT OR UPDATE ON skills
    FOR EACH ROW EXECUTE FUNCTION guard_skill();

CREATE FUNCTION guard_skill_in_use() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF is_a_program() THEN RAISE EXCEPTION 'only a person can choose a skill'; END IF;
    IF NOT EXISTS (SELECT 1 FROM skills s WHERE s.tenant_id = NEW.tenant_id AND s.name = NEW.name
                   AND s.version = NEW.version AND s.state = 'released') THEN
        RAISE EXCEPTION 'this version is not released';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_skill_in_use BEFORE INSERT OR UPDATE ON skills_in_use
    FOR EACH ROW EXECUTE FUNCTION guard_skill_in_use();
CREATE TRIGGER only_a_person BEFORE DELETE ON skills_in_use
    FOR EACH ROW EXECUTE FUNCTION only_a_person();

-- Your mark on an answer. Each one is a case for later tests.
CREATE TABLE answer_marks (
    tenant_id uuid NOT NULL,
    run_id uuid NOT NULL,
    good boolean NOT NULL,
    -- For a wrong answer: what is right, if you say it.
    right_answer text NOT NULL DEFAULT '' CHECK (length(right_answer) <= 2000),
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, run_id),
    FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE CASCADE
);
CREATE TRIGGER only_a_person BEFORE INSERT OR UPDATE OR DELETE ON answer_marks
    FOR EACH ROW EXECUTE FUNCTION only_a_person();

DO $$ DECLARE name text; BEGIN
    FOREACH name IN ARRAY ARRAY['skills', 'skills_in_use', 'answer_marks'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY own_space ON %I USING (tenant_id = current_tenant()) '
                       'WITH CHECK (tenant_id = current_tenant())', name);
        EXECUTE format('GRANT SELECT ON %I TO finbuzz_app', name);
    END LOOP;
END $$;
GRANT INSERT, DELETE ON skills_in_use, answer_marks TO finbuzz_app;
GRANT UPDATE (version, at) ON skills_in_use TO finbuzz_app;
GRANT UPDATE (good, right_answer, at) ON answer_marks TO finbuzz_app;
GRANT INSERT ON skills TO finbuzz_app;
GRANT UPDATE (state, decided_at) ON skills TO finbuzz_app;
GRANT UPDATE (test) ON skills TO finbuzz_worker;
