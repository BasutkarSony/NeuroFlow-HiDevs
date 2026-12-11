-- Give every pipeline an explicit tenant owner.
-- Existing rows are adopted at application startup by the configured single
-- client (auth_client_id); the column remains nullable until that adoption runs.
ALTER TABLE pipelines
    ADD COLUMN IF NOT EXISTS client_id TEXT;

ALTER TABLE pipelines
    DROP CONSTRAINT IF EXISTS pipelines_name_key;

CREATE UNIQUE INDEX IF NOT EXISTS pipelines_client_name_uidx
    ON pipelines (client_id, name);
