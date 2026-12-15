-- Foreign-key columns that had no leading index.
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_approvals_business      ON approvals (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_approvals_snapshot      ON approvals (snapshot_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_approval_codes_snapshot ON approval_codes (snapshot_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_findings_business       ON findings (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_findings_task           ON findings (task_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_insights_business       ON insights (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_insights_task           ON insights (task_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_trace_events_business   ON trace_events (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_snapshots_business      ON snapshots (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_snapshots_task          ON snapshots (task_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_bank_links_business     ON bank_links (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_bank_link_visits_link   ON bank_link_visits (link_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_filing_attempts_business ON filing_attempts (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_tasks_business          ON tasks (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_seals_business          ON seals (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_claims_business         ON claims (business_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_claim_citations_clause  ON claim_citations (clause_id);
