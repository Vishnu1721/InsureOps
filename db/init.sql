CREATE TABLE orders (
    id text PRIMARY KEY,
    business text NOT NULL,
    recorded_plan text NOT NULL CHECK (recorded_plan IN ('paid_in_full', 'financed')),
    signed_plan text NOT NULL CHECK (signed_plan IN ('paid_in_full', 'financed')),
    activated_at timestamptz
);

CREATE TABLE lender_snapshots (
    order_id text NOT NULL REFERENCES orders(id),
    observed_at timestamptz NOT NULL,
    funding_status text NOT NULL CHECK (funding_status IN ('pending', 'funded')),
    PRIMARY KEY (order_id, observed_at)
);

CREATE TABLE order_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id text NOT NULL REFERENCES orders(id),
    action text NOT NULL,
    reason text NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT now()
);

CREATE VIEW activation_queue AS
SELECT o.*, l.observed_at, l.funding_status,
    CASE
        WHEN o.recorded_plan <> o.signed_plan THEN 'payment_plan_mismatch'
        WHEN o.signed_plan = 'paid_in_full' THEN 'ready'
        WHEN l.observed_at IS NULL THEN 'missing_lender_record'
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
) AS l ON true;

INSERT INTO orders (id, business, recorded_plan, signed_plan) VALUES
    ('IO-101', 'Cedar Ridge Roofing', 'paid_in_full', 'financed'),
    ('IO-102', 'Northline Plumbing', 'paid_in_full', 'paid_in_full'),
    ('IO-103', 'Juniper Landscaping', 'financed', 'financed'),
    ('IO-104', 'Willow Bakery', 'financed', 'financed'),
    ('IO-105', 'Copperline Electric', 'financed', 'financed'),
    ('IO-106', 'Elm Street Auto', 'financed', 'financed'),
    ('IO-107', 'Silver Oak Carpentry', 'paid_in_full', 'financed');

INSERT INTO lender_snapshots VALUES
    ('IO-101', now(), 'pending'),
    ('IO-103', now(), 'funded'),
    ('IO-105', now() - interval '2 days', 'funded'),
    ('IO-106', now(), 'pending'),
    ('IO-103', now() - interval '1 hour', 'pending'),
    ('IO-107', now(), 'funded');
