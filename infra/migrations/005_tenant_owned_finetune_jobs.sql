-- Add explicit tenant ownership to fine-tuning jobs.
-- Existing jobs are adopted by the configured single API client at startup.
ALTER TABLE finetune_jobs
    ADD COLUMN IF NOT EXISTS client_id TEXT;

CREATE INDEX IF NOT EXISTS finetune_jobs_client_created_idx
    ON finetune_jobs (client_id, created_at DESC);
