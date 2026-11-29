CREATE TABLE IF NOT EXISTS onboarding_sessions (
    id uuid PRIMARY KEY,
    questionnaire_version text NOT NULL,
    mode text NOT NULL CHECK (mode IN ('text', 'voice')),
    status text NOT NULL DEFAULT 'collecting'
        CHECK (status IN ('collecting', 'review', 'approved')),
    state jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS onboarding_turns (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES onboarding_sessions(id),
    turn_id uuid NOT NULL,
    caller_text text NOT NULL,
    reply text NOT NULL,
    UNIQUE (session_id, turn_id)
);
