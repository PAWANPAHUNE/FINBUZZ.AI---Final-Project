-- Jobs that run by themselves on trading days. All are off until a person switches one on.
CREATE TABLE schedules (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    name text NOT NULL CHECK (length(name) <= 60),
    user_id uuid NOT NULL REFERENCES auth.users ON DELETE CASCADE,
    -- Time of day in India.
    at time NOT NULL,
    is_on boolean NOT NULL DEFAULT false,
    -- Only times after this count, so switching a job on never runs it for the past.
    since timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, name)
);
ALTER TABLE schedules ENABLE ROW LEVEL SECURITY;
ALTER TABLE schedules FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON schedules
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
GRANT SELECT, INSERT, UPDATE ON schedules TO finbuzz_app;
CREATE TRIGGER only_a_person BEFORE INSERT OR UPDATE OR DELETE ON schedules
    FOR EACH ROW EXECUTE FUNCTION only_a_person();

-- One row for each market day of a job: it ran, or it was missed.
CREATE TABLE schedule_days (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL,
    name text NOT NULL,
    day date NOT NULL,
    status text NOT NULL CHECK (status IN ('ran', 'missed')),
    run_id uuid,
    is_late boolean NOT NULL DEFAULT false,
    due_at timestamptz NOT NULL,
    -- What the computer's clock said, and whether prices showed that this day had really come.
    claimed_at timestamptz NOT NULL,
    is_proved boolean NOT NULL,
    -- Made while the clock ran ahead. The real day gets its own run.
    is_void boolean NOT NULL DEFAULT false,
    FOREIGN KEY (tenant_id, name) REFERENCES schedules ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE CASCADE,
    CHECK ((status = 'ran') = (run_id IS NOT NULL))
);
-- What makes a second run of one day impossible, also with two workers.
CREATE UNIQUE INDEX one_run_a_day ON schedule_days (tenant_id, name, day) WHERE NOT is_void;
ALTER TABLE schedule_days ENABLE ROW LEVEL SECURITY;
ALTER TABLE schedule_days FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON schedule_days
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
GRANT SELECT ON schedule_days TO finbuzz_app;
GRANT INSERT, UPDATE (is_void) ON schedule_days TO finbuzz_worker;

CREATE FUNCTION auth.schedules_on()
RETURNS TABLE (tenant_id uuid, user_id uuid, user_class text, name text, at time, since timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT s.tenant_id, s.user_id, u.user_class, s.name, s.at, s.since
   FROM schedules s JOIN auth.users u ON u.id = s.user_id AND u.tenant_id = s.tenant_id
   WHERE s.is_on $$;
REVOKE ALL ON FUNCTION auth.schedules_on() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.schedules_on() TO finbuzz_worker;

-- Days of economic figures and policy meetings that the user copied from the official calendars.
CREATE TABLE release_dates (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    key text NOT NULL,
    day date NOT NULL,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    country text NOT NULL CHECK (country IN ('IN', 'US')),
    weight smallint NOT NULL CHECK (weight BETWEEN 1 AND 3),
    forecast text NOT NULL DEFAULT '' CHECK (length(forecast) <= 60),
    link text NOT NULL DEFAULT '' CHECK (length(link) <= 500),
    is_gone boolean NOT NULL DEFAULT false,
    at timestamptz NOT NULL DEFAULT now(),
    -- When it was replaced or taken off: a look at an earlier day still sees it.
    gone_at timestamptz,
    UNIQUE (tenant_id, key)
);
CREATE UNIQUE INDEX ON release_dates (tenant_id, country, day, lower(name)) WHERE NOT is_gone;
ALTER TABLE release_dates ENABLE ROW LEVEL SECURITY;
ALTER TABLE release_dates FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON release_dates
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
GRANT SELECT ON release_dates TO finbuzz_app;
GRANT INSERT, UPDATE (is_gone, gone_at) ON release_dates TO finbuzz_worker;
