-- Whether anybody has files or something else that only the key of the files opens, so that a lost key
-- is never replaced by a new one that opens none of it. A portfolio is sealed too, and so is the
-- draft of one in a question that waits and in the steps of a run (files/store.py seal). It tells
-- yes or no and nothing else.
CREATE FUNCTION auth.files_exist() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT EXISTS (SELECT FROM files)
       OR EXISTS (SELECT FROM portfolio_versions WHERE kind = 'saved')
       OR EXISTS (SELECT FROM approvals WHERE given @? '$.** ? (exists(@.sealed))')
       OR EXISTS (SELECT FROM run_steps WHERE response @? '$.** ? (exists(@.sealed))')
       OR EXISTS (SELECT FROM runs WHERE input @? '$.** ? (exists(@.sealed))'
                  OR result @? '$.** ? (exists(@.sealed))') $$;
REVOKE ALL ON FUNCTION auth.files_exist() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.files_exist() TO finbuzz_app;
