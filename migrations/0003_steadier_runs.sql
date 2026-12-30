-- Runs that wait no longer hold a place, and a run that could be charged stays stopped.

-- Each stretch of work on a run, from start to pause, has a number of its own.
ALTER TABLE runs ADD COLUMN turn integer NOT NULL DEFAULT 0;
CREATE INDEX ON runs (resume_at) WHERE status = 'paused';
CREATE UNIQUE INDEX one_open_run ON runs (tenant_id, kind)
    WHERE kind IN ('exam', 'improve') AND status IN ('queued', 'running', 'paused');

-- Why this provider may not be used until the user says "Go on now". Null when it may.
ALTER TABLE provider_state ADD COLUMN blocked text;

DROP FUNCTION auth.take_runs();
-- Hands out runs that are new, that the user wants to steer, or whose waiting time is over.
CREATE FUNCTION auth.take_runs()
RETURNS TABLE (id uuid, tenant_id uuid, kind text, action text, turn integer)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS
$$ INSERT INTO worker_beat VALUES (true, now()) ON CONFLICT (one) DO UPDATE SET at = now();
   WITH mine AS (
       SELECT r.id, coalesce(r.wanted, 'start') AS action FROM runs r
       WHERE r.status = 'queued'
          OR (r.status = 'paused' AND (r.wanted IS NOT NULL OR r.resume_at <= now()))
          OR (r.status = 'running' AND r.wanted = 'cancel')
       ORDER BY r.created_at FOR UPDATE SKIP LOCKED LIMIT 20)
   UPDATE runs r SET wanted = NULL, turn = r.turn + 1, resume_at = NULL,
       status = CASE WHEN mine.action = 'cancel' THEN 'cancelled' ELSE 'running' END,
       finished_at = CASE WHEN mine.action = 'cancel' THEN now() END
   FROM mine WHERE r.id = mine.id
   RETURNING r.id, r.tenant_id, r.kind, mine.action, r.turn $$;
REVOKE ALL ON FUNCTION auth.take_runs() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.take_runs() TO finbuzz_worker;
