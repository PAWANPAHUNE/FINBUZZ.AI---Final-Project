-- What only the user can know and says once, such as the broker's plan or "all my trades are in
-- this journal". The newest row of a kind counts, for as long as its kind may count.
CREATE TABLE risk_words (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    key text NOT NULL,
    market text NOT NULL CHECK (market IN ('IN', 'US')),
    kind text NOT NULL CHECK (kind IN ('broker', 'posture', 'journal_complete', 'first_trade')),
    value jsonb NOT NULL,
    -- The market's own day on which it was said.
    day date NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key, kind)
);
CREATE INDEX ON risk_words (tenant_id, market, kind, id DESC);

ALTER TABLE risk_words ENABLE ROW LEVEL SECURITY;
ALTER TABLE risk_words FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON risk_words USING (tenant_id = current_tenant())
    WITH CHECK (tenant_id = current_tenant());
GRANT SELECT ON risk_words TO finbuzz_app;
GRANT INSERT ON risk_words TO finbuzz_worker;
