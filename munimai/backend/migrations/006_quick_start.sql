-- Demo start without a phone number: a business is opened with just a company name and a GST number.
-- The GSTIN is the key that lets the same person come back to the same account (no OTP, so demo only).
ALTER TABLE owners ALTER COLUMN phone DROP NOT NULL;
ALTER TABLE owners ADD COLUMN IF NOT EXISTS gstin_key TEXT UNIQUE;
