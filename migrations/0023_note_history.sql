-- A note on an item that is written over, for example from a page that was opened earlier, stays.
CREATE TABLE item_notes_before (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    item_key text NOT NULL,
    note text NOT NULL,
    until timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON item_notes_before (tenant_id, item_key, id DESC);
ALTER TABLE item_notes_before ENABLE ROW LEVEL SECURITY;
ALTER TABLE item_notes_before FORCE ROW LEVEL SECURITY;
CREATE POLICY own_space ON item_notes_before
    USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
GRANT SELECT, INSERT, DELETE ON item_notes_before TO finbuzz_app;

CREATE FUNCTION keep_note() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO item_notes_before (tenant_id, item_key, note)
    VALUES (OLD.tenant_id, OLD.item_key, OLD.note);
    RETURN NEW;
END $$;
CREATE TRIGGER keep_note BEFORE UPDATE ON item_notes FOR EACH ROW
    WHEN (OLD.note <> '' AND OLD.note IS DISTINCT FROM NEW.note) EXECUTE FUNCTION keep_note();
