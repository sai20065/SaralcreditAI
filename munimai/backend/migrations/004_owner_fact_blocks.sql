-- A value the owner asked us to forget. The sync that rebuilds facts from the profile and documents skips these,
-- so forgetting sticks. A different value for the same key is not blocked.
CREATE TABLE IF NOT EXISTS owner_fact_blocks (
    business_id BIGINT      NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    key         TEXT        NOT NULL,
    value       TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, key, value)
);
