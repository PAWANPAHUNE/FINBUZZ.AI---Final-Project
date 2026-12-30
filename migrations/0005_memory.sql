-- Part 3: memory, evidence, dated links, what each note was used for, Obsidian and run capsules.
-- pgvector: `python -m finbuzz setup` says how to install it when it is missing.
CREATE EXTENSION IF NOT EXISTS vector;

-- "₹1,240" is one number and "bonds/shares" are two words.
CREATE FUNCTION search_words(p_text text) RETURNS tsvector
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS
$$ SELECT to_tsvector('english'::regconfig, regexp_replace(regexp_replace(p_text,
       '(\d),(?=\d)', '\1', 'g'), '([[:alpha:]]{3,})/(?=[[:alpha:]]{3,})', '\1 ', 'g')) $$;

CREATE TABLE memories (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    id uuid NOT NULL,
    type text NOT NULL CHECK (type IN ('working', 'episodic', 'semantic', 'procedural', 'user',
                                       'reflective', 'improvement', 'temporal')),
    level text NOT NULL DEFAULT 'you'
        CHECK (level IN ('you', 'agent', 'workflow', 'organisation')),
    -- Which agent or workflow. Empty for the other two levels.
    owner text NOT NULL DEFAULT '' CHECK ((owner <> '') = (level IN ('agent', 'workflow'))),
    privacy text NOT NULL CHECK (privacy IN ('public', 'personal', 'holdings')),
    -- The task a working note belongs to.
    run_id uuid,
    -- A repeat points at the note that was kept. When that one goes, it stands alone again.
    merged_into uuid,
    -- The version that you let into Obsidian and exports although it may name your own money.
    open_version integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE SET NULL (run_id),
    FOREIGN KEY (tenant_id, merged_into) REFERENCES memories ON DELETE SET NULL (merged_into)
);

-- A correction is a new version. Text is never changed in place.
CREATE TABLE memory_versions (
    tenant_id uuid NOT NULL,
    memory_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    text text NOT NULL CHECK (length(text) BETWEEN 1 AND 8000),
    -- What a later question would look like, when that is not what the text says.
    cue text NOT NULL DEFAULT '' CHECK (length(cue) <= 4000),
    status text NOT NULL CHECK (status IN ('checked', 'user_stated', 'model_view')),
    origin text NOT NULL CHECK (origin IN ('you', 'finbuzz', 'model', 'outside')),
    source jsonb NOT NULL,
    ai_process boolean NOT NULL,
    page text NOT NULL DEFAULT '',
    confidence real CHECK (confidence BETWEEN 0 AND 1),
    true_from date,
    true_to date CHECK (true_to >= true_from),
    published_on date,
    received_at timestamptz NOT NULL DEFAULT now(),
    -- The first day this could be known: when it was published, or else when Finbuzz got it.
    known_from date NOT NULL GENERATED ALWAYS AS
        (coalesce(published_on, (received_at AT TIME ZONE 'Asia/Kolkata')::date)) STORED,
    why text NOT NULL DEFAULT '' CHECK (length(why) <= 4000),
    words tsvector NOT NULL GENERATED ALWAYS AS
        (setweight(search_words(title), 'B') || setweight(search_words(cue), 'B')
         || search_words(text)) STORED,
    PRIMARY KEY (tenant_id, memory_id, version),
    FOREIGN KEY (tenant_id, memory_id) REFERENCES memories ON DELETE CASCADE,
    -- Who says it decides how far it may be trusted.
    CHECK (CASE origin WHEN 'you' THEN status = 'user_stated'
                       WHEN 'finbuzz' THEN status = 'checked' ELSE status = 'model_view' END)
);
CREATE INDEX ON memory_versions USING gin (words);

-- Text from outside, and what a model wrote, can never become a goal, a limit or a way of working.
CREATE FUNCTION guard_memory() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE kind text;
BEGIN
    SELECT type INTO kind FROM memories WHERE tenant_id = NEW.tenant_id AND id = NEW.memory_id;
    IF (kind = 'user' AND NEW.origin <> 'you')
       OR (kind = 'procedural' AND NEW.origin NOT IN ('you', 'finbuzz'))
       OR (kind = 'reflective' AND NEW.origin = 'outside') THEN
        RAISE EXCEPTION 'a % note may not come from %', kind, NEW.origin
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_memory BEFORE INSERT OR UPDATE ON memory_versions
    FOR EACH ROW EXECUTE FUNCTION guard_memory();

-- Evidence: text from outside, split into pieces that keep their place.
CREATE TABLE documents (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    id uuid NOT NULL,
    kind text NOT NULL CHECK (length(kind) BETWEEN 1 AND 40),
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 300),
    symbol text NOT NULL DEFAULT '',
    market text NOT NULL DEFAULT 'IN',
    period text NOT NULL DEFAULT '',
    link text NOT NULL DEFAULT '',
    privacy text NOT NULL CHECK (privacy IN ('public', 'personal', 'holdings')),
    source jsonb NOT NULL,
    ai_process boolean NOT NULL,
    published_on date,
    received_at timestamptz NOT NULL DEFAULT now(),
    known_from date NOT NULL GENERATED ALWAYS AS
        (coalesce(published_on, (received_at AT TIME ZONE 'Asia/Kolkata')::date)) STORED,
    hash text NOT NULL,
    -- The text alone. The same text under another title keeps the strictest rights of all copies.
    text_hash text NOT NULL,
    -- You let this text into exports although it may name your own money.
    may_leave boolean NOT NULL DEFAULT false,
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, hash)
);
CREATE INDEX ON documents (tenant_id, text_hash);
CREATE INDEX ON documents (tenant_id, symbol, known_from);
CREATE TABLE chunks (
    tenant_id uuid NOT NULL,
    document_id uuid NOT NULL,
    number integer NOT NULL,
    section text NOT NULL DEFAULT '',
    page integer,
    -- Title, period and section, so a piece can be found by what it belongs to.
    heading text NOT NULL,
    text text NOT NULL CHECK (length(text) BETWEEN 1 AND 20000),
    words tsvector NOT NULL GENERATED ALWAYS AS
        (setweight(search_words(heading), 'B') || search_words(text)) STORED,
    PRIMARY KEY (tenant_id, document_id, number),
    FOREIGN KEY (tenant_id, document_id) REFERENCES documents ON DELETE CASCADE
);
CREATE INDEX ON chunks USING gin (words);

-- One vector for each part of a text, with the model that made it. A search compares them one by
-- one: an exact answer stays right after the permission and date filters.
CREATE TABLE memory_vectors (
    tenant_id uuid NOT NULL,
    memory_id uuid NOT NULL,
    version integer NOT NULL,
    model text NOT NULL,
    part integer NOT NULL,
    vector vector NOT NULL,
    PRIMARY KEY (tenant_id, memory_id, version, model, part),
    FOREIGN KEY (tenant_id, memory_id, version) REFERENCES memory_versions ON DELETE CASCADE
);
-- Only for proposing repeats among thousands of notes, where a missed pair does no harm.
CREATE INDEX memory_near ON memory_vectors USING hnsw ((vector::vector(384)) vector_cosine_ops)
    WHERE part = 0 AND vector_dims(vector) = 384;
CREATE TABLE chunk_vectors (
    tenant_id uuid NOT NULL,
    document_id uuid NOT NULL,
    number integer NOT NULL,
    model text NOT NULL,
    part integer NOT NULL,
    vector vector NOT NULL,
    PRIMARY KEY (tenant_id, document_id, number, model, part),
    FOREIGN KEY (tenant_id, document_id, number) REFERENCES chunks ON DELETE CASCADE
);

-- What a note was worked out from. Deleting the origin deletes the note too.
CREATE TABLE memory_origins (
    tenant_id uuid NOT NULL,
    memory_id uuid NOT NULL,
    from_memory uuid,
    from_document uuid,
    -- You wrote it, starting from the other note. It takes over the rights, but it stays when the
    -- other one is deleted.
    own_words boolean NOT NULL DEFAULT false,
    CHECK (num_nonnulls(from_memory, from_document) = 1),
    UNIQUE NULLS NOT DISTINCT (tenant_id, memory_id, from_memory, from_document),
    FOREIGN KEY (tenant_id, memory_id) REFERENCES memories ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, from_memory) REFERENCES memories ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, from_document) REFERENCES documents ON DELETE CASCADE
);

-- The relationship map.
CREATE TABLE entities (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('company', 'person', 'fund', 'sector', 'event', 'thesis',
                                       'lesson')),
    name text NOT NULL CHECK (length(name) BETWEEN 2 AND 200),
    PRIMARY KEY (tenant_id, id)
);
CREATE UNIQUE INDEX ON entities (tenant_id, kind, lower(name));
CREATE TABLE mentions (
    tenant_id uuid NOT NULL,
    entity_id uuid NOT NULL,
    memory_id uuid,
    document_id uuid,
    -- The first day on which the text named it.
    known_from date NOT NULL,
    CHECK (num_nonnulls(memory_id, document_id) = 1),
    UNIQUE NULLS NOT DISTINCT (tenant_id, entity_id, memory_id, document_id),
    FOREIGN KEY (tenant_id, entity_id) REFERENCES entities ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, memory_id) REFERENCES memories ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, document_id) REFERENCES documents ON DELETE CASCADE
);
CREATE TABLE entity_links (
    tenant_id uuid NOT NULL,
    id uuid NOT NULL,
    from_id uuid NOT NULL,
    relation text NOT NULL CHECK (length(relation) BETWEEN 1 AND 60),
    to_id uuid NOT NULL CHECK (to_id <> from_id),
    -- Every link has the note or document that says so, with its privacy. Since when and until
    -- when it held is in the version of that note that was known on the day in question.
    memory_id uuid,
    document_id uuid,
    CHECK (num_nonnulls(memory_id, document_id) = 1),
    known_from date NOT NULL,
    -- The last version of its note that says so. The link ends when that one is corrected.
    last_version integer,
    PRIMARY KEY (tenant_id, id),
    FOREIGN KEY (tenant_id, from_id) REFERENCES entities ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, to_id) REFERENCES entities ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, memory_id) REFERENCES memories ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, document_id) REFERENCES documents ON DELETE CASCADE
);
CREATE INDEX ON entity_links (tenant_id, from_id);
CREATE INDEX ON entity_links (tenant_id, to_id);

-- Which run wrote, showed or used which note. It ranks notes, and it finds every copy to delete.
CREATE TABLE memory_uses (
    tenant_id uuid NOT NULL,
    run_id uuid NOT NULL,
    memory_id uuid,
    document_id uuid,
    how text NOT NULL CHECK (how IN ('written', 'shown', 'asked')),
    helpful boolean,
    at timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(memory_id, document_id) = 1),
    UNIQUE NULLS NOT DISTINCT (tenant_id, run_id, memory_id, document_id, how),
    FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, memory_id) REFERENCES memories ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, document_id) REFERENCES documents ON DELETE CASCADE
);
CREATE INDEX ON memory_uses (tenant_id, memory_id);

-- A corrected answer as a test case: this question must not be answered that way again.
CREATE TABLE own_cases (
    tenant_id uuid NOT NULL,
    memory_id uuid NOT NULL,
    run_id uuid NOT NULL,
    question text NOT NULL,
    wrong_answer text NOT NULL,
    right_answer text NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, memory_id),
    FOREIGN KEY (tenant_id, memory_id) REFERENCES memories ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE memory_conflicts (
    tenant_id uuid NOT NULL,
    first_id uuid NOT NULL,
    second_id uuid NOT NULL,
    -- A pair is about these two wordings and is shown only where both of them are.
    first_version integer NOT NULL,
    second_version integer NOT NULL,
    why text NOT NULL,
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'both_right')),
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, first_id, second_id, first_version, second_version),
    FOREIGN KEY (tenant_id, first_id) REFERENCES memories ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, second_id) REFERENCES memories ON DELETE CASCADE
);

-- The Obsidian file of each note as Finbuzz last wrote or read it, anywhere in the folder.
CREATE TABLE vault_files (
    tenant_id uuid NOT NULL,
    memory_id uuid NOT NULL,
    file text NOT NULL,
    -- The fingerprint of what Finbuzz wrote, or of a file in which only its top was changed.
    hash text NOT NULL,
    -- The fingerprint at the last sync. It tells an edit that you undid from one never decided.
    seen text NOT NULL,
    version integer NOT NULL,
    -- The lines Finbuzz wrote below its mark. Any other line there is yours.
    below text[] NOT NULL DEFAULT '{}',
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, memory_id),
    FOREIGN KEY (tenant_id, memory_id) REFERENCES memories ON DELETE CASCADE
);
-- Kinds of notes that you let into Obsidian and exports as a whole.
CREATE TABLE open_kinds (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    kind text NOT NULL,
    PRIMARY KEY (tenant_id, kind)
);
-- What you changed there, until you decide. Each wording is a row of its own. "lines" are your own
-- lines from the top of a file that had to go.
CREATE TABLE vault_changes (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('new', 'edited', 'removed', 'lines')),
    memory_id uuid,
    -- For a new file that began as a copy of this note. It goes when the note is deleted.
    copy_of uuid,
    file text NOT NULL,
    hash text NOT NULL,
    title text NOT NULL DEFAULT '',
    text text NOT NULL DEFAULT '',
    -- The version the edit started from. A newer one means both sides changed.
    base_version integer,
    status text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'refused')),
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, id),
    CHECK (memory_id IS NOT NULL OR kind IN ('new', 'lines')),
    FOREIGN KEY (tenant_id, memory_id) REFERENCES memories ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, copy_of) REFERENCES memories ON DELETE CASCADE
);

-- A long run on one page. `kept` holds limits, approvals, decisions and evidence, copied by code.
CREATE TABLE capsules (
    tenant_id uuid NOT NULL,
    run_id uuid NOT NULL,
    number integer NOT NULL CHECK (number > 0),
    kept text NOT NULL,
    kept_hash text NOT NULL,
    moving jsonb NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, run_id, number),
    FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE CASCADE
);

DO $$ DECLARE name text; BEGIN
    FOREACH name IN ARRAY ARRAY['memories', 'memory_versions', 'documents', 'chunks',
        'memory_vectors', 'chunk_vectors', 'memory_origins', 'entities', 'mentions',
        'entity_links', 'memory_uses', 'own_cases', 'memory_conflicts', 'vault_files',
        'vault_changes', 'open_kinds', 'capsules'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY own_space ON %I USING (tenant_id = current_tenant()) '
                       'WITH CHECK (tenant_id = current_tenant())', name);
        EXECUTE format('GRANT SELECT ON %I TO finbuzz_app', name);
        EXECUTE format('GRANT INSERT, DELETE ON %I TO finbuzz_worker', name);
    END LOOP;
END $$;
-- The web app only reads. The worker changes a few marks, never a text.
GRANT UPDATE (merged_into, privacy, open_version) ON memories TO finbuzz_worker;
GRANT UPDATE (ai_process) ON memory_versions TO finbuzz_worker;
GRANT UPDATE (privacy, source, ai_process, may_leave) ON documents TO finbuzz_worker;
GRANT UPDATE (known_from) ON mentions TO finbuzz_worker;
GRANT UPDATE (last_version) ON entity_links TO finbuzz_worker;
GRANT UPDATE (helpful) ON memory_uses TO finbuzz_worker;
GRANT UPDATE (status) ON memory_conflicts, vault_changes TO finbuzz_worker;
GRANT UPDATE (file) ON vault_changes TO finbuzz_worker;
GRANT UPDATE (file, hash, seen, version, below, at) ON vault_files TO finbuzz_worker;
REVOKE DELETE ON capsules FROM finbuzz_worker;

-- A run also records which notes it was given.
ALTER TABLE run_steps DROP CONSTRAINT run_steps_kind_check;
ALTER TABLE run_steps ADD CONSTRAINT run_steps_kind_check
    CHECK (kind IN ('model', 'tool', 'check', 'failure', 'memory'));

CREATE FUNCTION without_text(p_in jsonb, p_text text) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE AS $$
BEGIN
    RETURN CASE jsonb_typeof(p_in)
        WHEN 'string' THEN to_jsonb(replace(p_in #>> '{}', p_text, '[deleted note]'))
        WHEN 'array' THEN (SELECT coalesce(jsonb_agg(without_text(e, p_text) ORDER BY n), '[]')
                           FROM jsonb_array_elements(p_in) WITH ORDINALITY AS a (e, n))
        WHEN 'object' THEN (SELECT coalesce(jsonb_object_agg(k, without_text(v, p_text)), '{}')
                            FROM jsonb_each(p_in) AS o (k, v))
        ELSE p_in END;
END $$;

-- The one exception to "a finished step is never changed": a deleted note leaves the records too.
-- Only runs that held the note are touched, and only in the caller's own space.
CREATE FUNCTION auth.forget_in_runs(p_memories uuid[], p_documents uuid[], p_texts text[])
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    space uuid := current_tenant();
    touched uuid[];
    wrote uuid[];
    one text;
    -- The same words as they stand inside the text of a JSON value: a quick look before the work.
    written text;
BEGIN
    SELECT array_agg(DISTINCT run_id), array_agg(DISTINCT run_id) FILTER (WHERE how = 'written')
    INTO touched, wrote FROM memory_uses
    WHERE tenant_id = space AND (memory_id = ANY(p_memories) OR document_id = ANY(p_documents));
    -- Memory's own runs always count. Lists of changes and pairs are cleared whole: they can hold
    -- an earlier wording that is kept nowhere else.
    SELECT touched || array_agg(id), wrote || array_agg(id) FILTER
        (WHERE ref IN ('memory.sync', 'memory.tidy'))
    INTO touched, wrote FROM runs WHERE tenant_id = space AND ref LIKE 'memory.%';
    -- A workflow or a Gym task holds what the runs below it found.
    WITH RECURSIVE above (id) AS (
        SELECT unnest(touched) UNION SELECT r.parent_id FROM runs r JOIN above ON r.id = above.id
        WHERE r.parent_id IS NOT NULL)
    SELECT array_agg(id) INTO touched FROM above;
    UPDATE runs SET title = ref, partial = '', reason = '',
        input = input || '{"given": {}, "asked": ""}',
        result = CASE WHEN jsonb_typeof(result -> 'payload') = 'object' THEN
            jsonb_set(result, '{payload}', '{"headline": "A note in this result was deleted.", "facts": [],
                "tables": [], "charts": [], "notes": [], "files": [], "data": {}}')
            ELSE result END
    WHERE tenant_id = space AND id = ANY(wrote) AND kind = 'service';
    FOREACH one IN ARRAY p_texts LOOP
        CONTINUE WHEN length(one) < 3;
        written := to_jsonb(one)::text;
        written := substr(written, 2, length(written) - 2);
        UPDATE run_steps SET request = without_text(request, one),
                             response = without_text(response, one)
        WHERE tenant_id = space AND run_id = ANY(touched)
          AND (strpos(request::text, written) > 0 OR strpos(response::text, written) > 0);
        UPDATE runs SET input = without_text(input, one), result = without_text(result, one),
            title = left(replace(title, one, '[deleted note]'), 4000),
            partial = replace(partial, one, '[deleted note]')
        WHERE tenant_id = space AND id = ANY(touched)
          AND (strpos(input::text, written) > 0 OR strpos(result::text, written) > 0
               OR strpos(title, one) > 0 OR strpos(partial, one) > 0);
        UPDATE own_cases SET wrong_answer = replace(wrong_answer, one, '[deleted note]')
        WHERE tenant_id = space AND run_id = ANY(touched);
        -- Limits, approvals and decisions stay as they are, even in the same words: a deleted
        -- note may not loosen a limit.
        UPDATE capsules SET moving = without_text(moving, one)
        WHERE tenant_id = space AND run_id = ANY(touched);
        -- A capsule that was changed behind Finbuzz's back keeps its wrong fingerprint.
        UPDATE capsules c SET kept = n.kept,
            kept_hash = encode(sha256(convert_to(n.kept, 'UTF8')), 'hex')
        FROM (SELECT run_id, number, jsonb_set(kept::jsonb, '{evidence}',
                  without_text(kept::jsonb -> 'evidence', one))::text AS kept
              FROM capsules WHERE tenant_id = space AND run_id = ANY(touched)
                AND kept_hash = encode(sha256(convert_to(kept, 'UTF8')), 'hex')) n
        WHERE c.tenant_id = space AND c.run_id = n.run_id AND c.number = n.number
          AND n.kept::jsonb <> c.kept::jsonb;
    END LOOP;
    RETURN (SELECT count(DISTINCT run_id) FROM memory_uses WHERE tenant_id = space
            AND (memory_id = ANY(p_memories) OR document_id = ANY(p_documents)));
END $$;
REVOKE ALL ON FUNCTION auth.forget_in_runs(uuid[], uuid[], text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.forget_in_runs(uuid[], uuid[], text[]) TO finbuzz_worker;
