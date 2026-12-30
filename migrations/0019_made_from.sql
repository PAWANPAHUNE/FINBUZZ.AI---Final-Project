-- What was read from a source that no hosted model may see keeps that rule when it is written down.
-- `made_from` holds those sources, and the files it came from. A transaction names them once
-- (services/rights.py) and a trigger writes them with every row, so no service can forget them.
-- A new table for what services work out or read from files gets the column and the trigger too.
CREATE FUNCTION made_from_now() RETURNS jsonb LANGUAGE sql STABLE AS
$$ SELECT COALESCE(NULLIF(current_setting('app.made_from', true), ''), '[]')::jsonb $$;

CREATE FUNCTION keep_made_from() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    SELECT COALESCE(jsonb_agg(DISTINCT one), '[]') INTO NEW.made_from
    FROM jsonb_array_elements(NEW.made_from || made_from_now()) one;
    RETURN NEW;
END $$;

DO $$
DECLARE name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['theses', 'thesis_events', 'risk_limits', 'risk_trips',
                                'risk_lifts', 'risk_checks', 'risk_rules', 'risk_switch',
                                'risk_words', 'portfolio_versions', 'quant_tries',
                                'release_dates'] LOOP
        EXECUTE format('ALTER TABLE %I ADD COLUMN made_from jsonb NOT NULL DEFAULT ''[]''', name);
        EXECUTE format('CREATE TRIGGER keep_made_from BEFORE INSERT OR UPDATE ON %I '
                       'FOR EACH ROW EXECUTE FUNCTION keep_made_from()', name);
    END LOOP;
END $$;

-- What a file that Finbuzz made rests on. Nothing in it may be opened to a model while one of these
-- is closed (files/store.py set_privacy).
ALTER TABLE files ADD COLUMN made_from jsonb NOT NULL DEFAULT '[]';

-- A file that was closed when it was deleted stays closed, also for what a run had read before.
CREATE TABLE closed_files (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    dataset text NOT NULL,
    PRIMARY KEY (tenant_id, dataset)
);
ALTER TABLE closed_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE closed_files FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON closed_files
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
GRANT SELECT ON closed_files TO finbuzz_app;

CREATE FUNCTION remember_closed() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    -- With the whole space nothing is left that could be closed.
    IF OLD.privacy <> 'model'
        AND EXISTS (SELECT 1 FROM auth.tenants WHERE id = OLD.tenant_id) THEN
        INSERT INTO closed_files
        VALUES (OLD.tenant_id, 'your ' || OLD.kind || ' file ' || left(OLD.id::text, 8))
        ON CONFLICT DO NOTHING;
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER remember_closed AFTER DELETE ON files
    FOR EACH ROW EXECUTE FUNCTION remember_closed();

-- The sources of a run with the rule that each file has now: its owner may have closed it while the
-- run was at work or waited for a yes.
CREATE FUNCTION rule_now(sources jsonb) RETURNS jsonb LANGUAGE sql STABLE AS
$$ SELECT COALESCE(jsonb_agg(CASE WHEN f.id IS NULL AND c.dataset IS NULL THEN one ELSE
        jsonb_set(one, '{rights,ai_process}', to_jsonb(COALESCE(f.privacy = 'model', false)))
        END ORDER BY place), '[]')
   FROM jsonb_array_elements(sources) WITH ORDINALITY held (one, place)
   LEFT JOIN files f ON one ->> 'provider' = 'you'
        AND one ->> 'dataset' = 'your ' || f.kind || ' file ' || left(f.id::text, 8)
   LEFT JOIN closed_files c ON one ->> 'provider' = 'you' AND one ->> 'dataset' = c.dataset $$;

-- One lock for each space: rows are saved with the rule of a file, or the rule changes, and never
-- both at once.
CREATE FUNCTION rule_of_files() RETURNS bigint LANGUAGE sql STABLE AS
$$ SELECT hashtextextended('rule_of_files:' || current_tenant(), 0) $$;

-- The rule of a file is the one its owner gives it now, also for what was taken from it before.
-- It runs as the owner of the tables, because the web app may not change them. The policy of each
-- table still keeps it in the space of the user who changed the file.
CREATE FUNCTION follow_file() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    place regclass;
    file text := 'your ' || NEW.kind || ' file ' || left(NEW.id::text, 8);
BEGIN
    PERFORM pg_advisory_xact_lock(rule_of_files());
    FOR place IN SELECT tgrelid FROM pg_trigger WHERE tgname = 'keep_made_from' LOOP
        EXECUTE format(
            'UPDATE %s SET made_from = (SELECT jsonb_agg(CASE WHEN one ->> ''dataset'' = $1 '
            'THEN jsonb_set(one, ''{rights,ai_process}'', $2) ELSE one END) '
            'FROM jsonb_array_elements(made_from) one) '
            'WHERE tenant_id = $3 AND made_from @> jsonb_build_array(jsonb_build_object('
            '''provider'', ''you'', ''dataset'', $1))', place)
        USING file, to_jsonb(NEW.privacy = 'model'), NEW.tenant_id;
    END LOOP;
    IF NEW.privacy <> 'model' THEN
        UPDATE files SET privacy = NEW.privacy WHERE tenant_id = NEW.tenant_id
            AND privacy = 'model' AND made_from @> jsonb_build_array(
                jsonb_build_object('provider', 'you', 'dataset', file));
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER follow_file AFTER UPDATE OF privacy ON files
    FOR EACH ROW EXECUTE FUNCTION follow_file();
