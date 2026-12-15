CREATE TABLE IF NOT EXISTS owners (
    id             BIGSERIAL PRIMARY KEY,
    phone          TEXT        NOT NULL UNIQUE CHECK (phone ~ '^\+91[6-9][0-9]{9}$'),
    name           TEXT        NOT NULL DEFAULT '',
    phone_verified BOOLEAN     NOT NULL DEFAULT FALSE,  -- stays FALSE until an OTP step exists
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS owner_sessions (
    token_hash TEXT PRIMARY KEY,
    owner_id   BIGINT      NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_owner_sessions_owner ON owner_sessions (owner_id);

ALTER TABLE businesses ADD COLUMN IF NOT EXISTS owner_id BIGINT REFERENCES owners(id) ON DELETE CASCADE;
CREATE UNIQUE INDEX IF NOT EXISTS businesses_owner_uidx ON businesses (owner_id) WHERE owner_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS business_images (
    business_id BIGINT      NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    kind        TEXT        NOT NULL CHECK (kind IN ('photo','logo')),
    jpeg        BYTEA       NOT NULL,
    sha256      TEXT        NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, kind)
);

CREATE TABLE IF NOT EXISTS listings (
    business_id BIGINT PRIMARY KEY REFERENCES businesses(id) ON DELETE CASCADE,
    file_id     TEXT        NOT NULL UNIQUE,
    listed      BOOLEAN     NOT NULL DEFAULT FALSE,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- marketplace ledger (was backend/data/market_ledger.json)
CREATE TABLE IF NOT EXISTS market_unlocks (
    id      TEXT PRIMARY KEY,
    bank_id TEXT        NOT NULL,
    file_id TEXT        NOT NULL,
    fee     INTEGER     NOT NULL DEFAULT 0,
    purpose TEXT        NOT NULL DEFAULT 'credit underwriting',
    at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (bank_id, file_id)
);
CREATE TABLE IF NOT EXISTS market_events (
    seq     BIGSERIAL PRIMARY KEY,
    id      TEXT        NOT NULL UNIQUE,
    at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    kind    TEXT        NOT NULL,
    file_id TEXT,
    bank_id TEXT,
    detail  JSONB       NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS idx_market_events_file ON market_events (file_id, seq DESC);
CREATE TABLE IF NOT EXISTS market_threads (
    id          TEXT PRIMARY KEY,
    file_id     TEXT        NOT NULL,
    bank_id     TEXT        NOT NULL DEFAULT '',
    question    TEXT        NOT NULL,
    answer      TEXT,
    asked_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    answered_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_market_threads_file ON market_threads (file_id, asked_at);
CREATE TABLE IF NOT EXISTS market_revoked (
    file_id TEXT PRIMARY KEY,
    by_who  TEXT        NOT NULL DEFAULT 'owner',
    at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS market_grievances (
    id      TEXT PRIMARY KEY,
    file_id TEXT,
    bank_id TEXT,
    body    TEXT        NOT NULL,
    contact TEXT        NOT NULL DEFAULT '',
    at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    status  TEXT        NOT NULL DEFAULT 'received',
    officer TEXT        NOT NULL
);

-- per-owner recall: what this business asked before, searchable by meaning
CREATE TABLE IF NOT EXISTS owner_notes (
    id          BIGSERIAL PRIMARY KEY,
    business_id BIGINT      NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    body        TEXT        NOT NULL,
    embedding   vector(1024),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_owner_notes_business ON owner_notes (business_id, created_at DESC);

-- Account Aggregator: consent lifecycle and fetched data, kept apart from the books
CREATE TABLE IF NOT EXISTS aa_consents (
    handle      TEXT PRIMARY KEY,
    business_id BIGINT      NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    provider    TEXT        NOT NULL DEFAULT 'sandbox',
    purpose     TEXT        NOT NULL,
    months      INTEGER     NOT NULL CHECK (months BETWEEN 1 AND 24),
    status      TEXT        NOT NULL CHECK (status IN ('requested','approved','rejected','revoked')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at  TIMESTAMPTZ,
    expires_at  TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_aa_consents_business ON aa_consents (business_id);
CREATE TABLE IF NOT EXISTS aa_fetches (
    consent_handle TEXT PRIMARY KEY REFERENCES aa_consents(handle) ON DELETE CASCADE,
    simulated      BOOLEAN     NOT NULL,
    summary        JSONB       NOT NULL,
    fetched_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
