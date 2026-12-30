-- Part 5: saved portfolios. Every change is a new version; no version is ever changed or removed.
CREATE TABLE portfolio_versions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    -- The run and step that saved it. A repeated step finds its own row and does nothing.
    key text NOT NULL,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
    -- Set by the trigger, one after the other, so "newest" has only one meaning.
    version integer NOT NULL,
    kind text NOT NULL CHECK (kind IN ('saved', 'deleted')),
    -- Holdings, rows that were not matched, cash, trades, income, targets, limits and sources,
    -- encrypted with the key of the files. A row that says "deleted" holds nothing.
    content jsonb NOT NULL CHECK (
        CASE kind WHEN 'deleted' THEN content = '{}'
        ELSE jsonb_typeof(content -> 'sealed') = 'string' AND content - 'sealed' - 'place' = '{}'
        END
    ),
    approval_id uuid UNIQUE,
    set_by text NOT NULL DEFAULT session_user,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key),
    UNIQUE (tenant_id, name, version),
    FOREIGN KEY (tenant_id, approval_id) REFERENCES approvals (tenant_id, id)
);

CREATE FUNCTION guard_portfolio() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE newest integer;
BEGIN
    -- Two changes at once wait for each other.
    PERFORM pg_advisory_xact_lock(hashtextextended('portfolio:' || NEW.tenant_id, 0));
    SELECT COALESCE(max(version), 0) INTO newest FROM portfolio_versions
        WHERE tenant_id = NEW.tenant_id AND name = NEW.name;
    NEW.version := newest + 1;
    -- The session's own user: SET ROLE cannot hide it.
    NEW.set_by := session_user;
    -- The yes of a person covers exactly these rows, this name and the version that it replaces.
    IF NOT EXISTS (
        SELECT 1 FROM approvals WHERE id = NEW.approval_id AND tenant_id = NEW.tenant_id
            AND status = 'used'
            AND given ->> 'name' = NEW.name
            AND (given ->> 'replaces')::integer = newest
            AND CASE NEW.kind WHEN 'saved' THEN given -> 'draft' = NEW.content
                ELSE action LIKE 'portfolio.delete%' AND NOT given ? 'draft' END
    ) THEN
        RAISE EXCEPTION 'a portfolio changes only after a yes to exactly this';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_portfolio BEFORE INSERT ON portfolio_versions
    FOR EACH ROW EXECUTE FUNCTION guard_portfolio();

ALTER TABLE portfolio_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE portfolio_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON portfolio_versions
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
GRANT SELECT ON portfolio_versions TO finbuzz_app;
GRANT INSERT ON portfolio_versions TO finbuzz_worker;
