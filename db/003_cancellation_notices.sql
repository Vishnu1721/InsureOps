CREATE TABLE IF NOT EXISTS cancellation_notices (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fingerprint text NOT NULL UNIQUE,
    body text NOT NULL,
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'review', 'reviewed')),
    attempts integer NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    received_at timestamptz NOT NULL DEFAULT now(),
    order_id text REFERENCES orders(id),
    cure_date date,
    excerpts jsonb,
    recommendation text,
    review_note text
);

CREATE INDEX IF NOT EXISTS cancellation_ready_jobs
ON cancellation_notices (available_at, id) WHERE status = 'queued';

CREATE TABLE IF NOT EXISTS cancellation_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    notice_id bigint NOT NULL REFERENCES cancellation_notices(id),
    action text NOT NULL,
    detail text NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT now()
);
