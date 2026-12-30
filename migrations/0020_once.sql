-- The key of the form or request that a run came from. When it comes a second time with the same
-- values, the first run counts and nothing starts again (harness/runs.py).
ALTER TABLE runs ADD COLUMN once text;
CREATE INDEX runs_once ON runs (tenant_id, once) WHERE once IS NOT NULL;
