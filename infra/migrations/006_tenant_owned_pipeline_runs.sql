-- Give every query run an explicit tenant owner, including runs without a pipeline.
ALTER TABLE pipeline_runs
    ADD COLUMN IF NOT EXISTS client_id TEXT;

UPDATE pipeline_runs pr
SET client_id = p.client_id
FROM pipelines p
WHERE pr.pipeline_id = p.id
  AND pr.client_id IS NULL
  AND p.client_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS pipeline_runs_client_created_idx
    ON pipeline_runs (client_id, created_at DESC);
