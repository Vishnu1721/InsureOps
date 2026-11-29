CREATE TABLE IF NOT EXISTS quote_runs (
    application_id uuid PRIMARY KEY REFERENCES onboarding_sessions(id),
    rules_version text NOT NULL,
    application jsonb NOT NULL,
    results jsonb,
    requested_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    CHECK ((completed_at IS NULL) = (results IS NULL))
);

CREATE INDEX IF NOT EXISTS quote_runs_pending
ON quote_runs (requested_at, application_id) WHERE completed_at IS NULL;
