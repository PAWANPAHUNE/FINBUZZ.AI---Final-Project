-- The number that is printed on a page, when it is another one than its place in the file.
ALTER TABLE chunks ADD COLUMN printed text NOT NULL DEFAULT '' CHECK (length(printed) <= 20);

-- Every figure of a results page of the exchange as that page gives it: nothing is worked out.
-- They go with their document.
CREATE TABLE filed_figures (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    document_id uuid NOT NULL,
    number integer NOT NULL,
    statement text NOT NULL CHECK (length(statement) BETWEEN 1 AND 200),
    label text NOT NULL CHECK (length(label) BETWEEN 1 AND 600),
    -- Whole rupees when it is money, else as it is written.
    value numeric NOT NULL,
    money boolean NOT NULL,
    starts date,
    ends date NOT NULL,
    period text NOT NULL,
    basis text NOT NULL DEFAULT '' CHECK (basis IN ('', 'consolidated', 'standalone')),
    audited boolean,
    PRIMARY KEY (tenant_id, document_id, number),
    FOREIGN KEY (tenant_id, document_id) REFERENCES documents ON DELETE CASCADE
);
ALTER TABLE filed_figures ENABLE ROW LEVEL SECURITY;
ALTER TABLE filed_figures FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON filed_figures USING (tenant_id = current_tenant())
    WITH CHECK (tenant_id = current_tenant());
GRANT SELECT ON filed_figures TO finbuzz_app;
GRANT INSERT, DELETE ON filed_figures TO finbuzz_worker;
