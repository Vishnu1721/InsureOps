CREATE TABLE IF NOT EXISTS partner_evidence (
    order_id text NOT NULL REFERENCES orders(id),
    source text NOT NULL CHECK (source IN ('carrier', 'lender')),
    observed_at timestamptz NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    normalized_value text NOT NULL,
    raw_payload text NOT NULL,
    PRIMARY KEY (order_id, source, observed_at)
);

CREATE OR REPLACE VIEW activation_queue AS
SELECT o.*, l.observed_at, l.funding_status,
    CASE
        WHEN o.recorded_plan <> o.signed_plan THEN 'payment_plan_mismatch'
        WHEN c.observed_at < now() - interval '24 hours' THEN 'stale_carrier_record'
        WHEN c.normalized_value <> o.signed_plan THEN 'carrier_plan_conflict'
        WHEN o.signed_plan = 'paid_in_full' THEN 'ready'
        WHEN l.observed_at IS NULL OR (
            ln.normalized_value = 'missing' AND ln.observed_at >= l.observed_at
        ) THEN 'missing_lender_record'
        WHEN l.observed_at > now() OR l.observed_at < now() - interval '24 hours'
            THEN 'stale_lender_record'
        WHEN l.funding_status <> 'funded' THEN 'funding_pending'
        ELSE 'ready'
    END AS check_result
FROM orders AS o
LEFT JOIN LATERAL (
    SELECT observed_at, funding_status FROM lender_snapshots
    WHERE order_id = o.id
    ORDER BY observed_at DESC LIMIT 1
) AS l ON true
LEFT JOIN LATERAL (
    SELECT observed_at, normalized_value FROM partner_evidence
    WHERE order_id = o.id AND source = 'carrier'
    ORDER BY observed_at DESC LIMIT 1
) AS c ON true
LEFT JOIN LATERAL (
    SELECT observed_at, normalized_value FROM partner_evidence
    WHERE order_id = o.id AND source = 'lender'
    ORDER BY observed_at DESC LIMIT 1
) AS ln ON true;
