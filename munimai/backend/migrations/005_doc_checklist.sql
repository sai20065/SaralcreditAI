-- What the owner told the documents helper about each paper a bank may ask for.
-- status: have | not_have | later.  'not_have' and 'have' are final: the helper never asks again.
-- 'later' is asked once more after snooze_until.  doc_id '__entity__' holds the business type choice in `choice`.
CREATE TABLE IF NOT EXISTS owner_doc_answers (
    business_id  BIGINT      NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    doc_id       TEXT        NOT NULL,
    status       TEXT        NOT NULL CHECK (status IN ('have', 'not_have', 'later')),
    choice       TEXT,
    times_asked  INTEGER     NOT NULL DEFAULT 1,
    snooze_until TIMESTAMPTZ,
    answered_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, doc_id)
);
CREATE INDEX IF NOT EXISTS owner_doc_answers_recent ON owner_doc_answers (business_id, answered_at DESC);

-- "Stop asking me": the helper stays quiet until this time.
CREATE TABLE IF NOT EXISTS owner_doc_pause (
    business_id  BIGINT      PRIMARY KEY REFERENCES businesses(id) ON DELETE CASCADE,
    paused_until TIMESTAMPTZ NOT NULL
);
