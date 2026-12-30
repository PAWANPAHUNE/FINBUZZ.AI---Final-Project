-- The tables of company research, the screens and the saved strategies keep the sources of each row,
-- as 0019 and 0025 do it: a promise from a filing that no model may read, a setup that closed prices
-- gave, the rules in a strategy file that stays on this computer.
-- Rows from before never said what they rest on, so they are closed to every model: of the
-- strategies only those that were imported, because all others were typed or made from typed words.
DO $$
DECLARE
    name text;
    before jsonb := jsonb_build_array(jsonb_build_object(
        'provider', 'what was saved before', 'dataset', 'its sources were not kept',
        'licence_id', 'unknown', 'retrieved_at', now(),
        'rights', jsonb_build_object('store', true, 'display_owner', true, 'derive', true)));
BEGIN
    FOREACH name IN ARRAY ARRAY['promises', 'setups', 'practices', 'issues', 'issue_facts',
                                'strategies', 'strategy_versions'] LOOP
        EXECUTE format('ALTER TABLE %I ADD COLUMN made_from jsonb NOT NULL DEFAULT %L', name,
                       CASE WHEN name LIKE 'strateg%' THEN '[]' ELSE before END);
        EXECUTE format('ALTER TABLE %I ALTER COLUMN made_from SET DEFAULT ''[]''', name);
    END LOOP;
    -- A migration belongs to no user, so the policies would hide every row from it.
    ALTER TABLE strategies NO FORCE ROW LEVEL SECURITY;
    ALTER TABLE strategy_versions NO FORCE ROW LEVEL SECURITY;
    ALTER TABLE strategy_versions DISABLE TRIGGER only_added;
    -- Later versions of an imported strategy often hold its rules.
    UPDATE strategy_versions v SET made_from = before WHERE EXISTS (
        SELECT 1 FROM strategy_versions i WHERE i.tenant_id = v.tenant_id
            AND i.strategy_id = v.strategy_id AND i.made_by = 'import' AND i.version <= v.version);
    UPDATE strategies s SET made_from = before WHERE EXISTS (
        SELECT 1 FROM strategy_versions i WHERE i.tenant_id = s.tenant_id
            AND i.strategy_id = s.id AND i.made_by = 'import');
    ALTER TABLE strategy_versions ENABLE TRIGGER only_added;
    ALTER TABLE strategies FORCE ROW LEVEL SECURITY;
    ALTER TABLE strategy_versions FORCE ROW LEVEL SECURITY;
    FOREACH name IN ARRAY ARRAY['promises', 'setups', 'practices', 'issues', 'issue_facts',
                                'strategies', 'strategy_versions'] LOOP
        EXECUTE format('CREATE TRIGGER keep_made_from BEFORE INSERT OR UPDATE ON %I '
                       'FOR EACH ROW EXECUTE FUNCTION keep_made_from()', name);
    END LOOP;
END $$;
