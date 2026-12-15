-- What the system knows about each business, one row per observation, with where it came from.
-- Contradictions are visible because the same key can hold values from different sources.
CREATE TABLE IF NOT EXISTS owner_facts (
    id          BIGSERIAL PRIMARY KEY,
    business_id BIGINT      NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    key         TEXT        NOT NULL,
    value       TEXT        NOT NULL,
    source      TEXT        NOT NULL CHECK (source IN ('stated','document','computed')),
    confidence  REAL        NOT NULL DEFAULT 1.0 CHECK (confidence BETWEEN 0 AND 1),
    observed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (business_id, key, source, value)
);
CREATE INDEX IF NOT EXISTS idx_owner_facts_business ON owner_facts (business_id, key, observed_at DESC);
