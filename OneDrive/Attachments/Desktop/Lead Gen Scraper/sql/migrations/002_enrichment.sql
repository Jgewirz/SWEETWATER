-- Migration 002: Enrichment Layer
-- Email discovery patterns and enrichment tracking

-- Email patterns discovered per domain
CREATE TABLE IF NOT EXISTS lead_email_patterns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    domain TEXT NOT NULL,
    pattern TEXT NOT NULL,
    confidence DECIMAL(3, 2) DEFAULT 0.5,
    sample_count INTEGER DEFAULT 1,
    last_verified TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),

    CONSTRAINT unique_domain_pattern UNIQUE(domain, pattern)
);

-- Enrichment requests tracking (for billing/rate limits)
CREATE TABLE IF NOT EXISTS lead_enrichment_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider TEXT NOT NULL,
    request_type TEXT NOT NULL,
    entity_type TEXT NOT NULL CHECK(entity_type IN ('company', 'contact')),
    entity_id UUID NOT NULL,

    request_data JSONB,
    response_data JSONB,
    credits_used INTEGER DEFAULT 1,

    status TEXT DEFAULT 'pending' CHECK(status IN ('pending', 'success', 'failed', 'rate_limited')),
    error_message TEXT,

    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Export history
CREATE TABLE IF NOT EXISTS lead_exports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    niche_id UUID REFERENCES lead_niches(id) ON DELETE SET NULL,

    export_type TEXT NOT NULL CHECK(export_type IN ('csv', 'json', 'xlsx')),
    filters_used JSONB DEFAULT '{}',

    company_count INTEGER DEFAULT 0,
    contact_count INTEGER DEFAULT 0,

    file_path TEXT,
    file_size_bytes BIGINT,

    status TEXT DEFAULT 'pending' CHECK(status IN ('pending', 'processing', 'completed', 'failed')),
    error_message TEXT,

    created_at TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_enrichment_provider ON lead_enrichment_requests(provider);
CREATE INDEX IF NOT EXISTS idx_enrichment_entity ON lead_enrichment_requests(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_enrichment_status ON lead_enrichment_requests(status);
CREATE INDEX IF NOT EXISTS idx_enrichment_created ON lead_enrichment_requests(created_at DESC);

CREATE INDEX IF NOT EXISTS idx_email_patterns_domain ON lead_email_patterns(domain);

CREATE INDEX IF NOT EXISTS idx_exports_niche ON lead_exports(niche_id);
CREATE INDEX IF NOT EXISTS idx_exports_status ON lead_exports(status);
CREATE INDEX IF NOT EXISTS idx_exports_created ON lead_exports(created_at DESC);

-- Function to get or create email pattern
CREATE OR REPLACE FUNCTION upsert_email_pattern(
    p_domain TEXT,
    p_pattern TEXT,
    p_confidence DECIMAL DEFAULT 0.5
) RETURNS UUID AS $$
DECLARE
    v_id UUID;
BEGIN
    INSERT INTO lead_email_patterns (domain, pattern, confidence, sample_count)
    VALUES (p_domain, p_pattern, p_confidence, 1)
    ON CONFLICT (domain, pattern) DO UPDATE
    SET
        sample_count = lead_email_patterns.sample_count + 1,
        confidence = GREATEST(lead_email_patterns.confidence, p_confidence),
        last_verified = NOW()
    RETURNING id INTO v_id;

    RETURN v_id;
END;
$$ LANGUAGE plpgsql;

-- View for lead quality overview
CREATE OR REPLACE VIEW lead_quality_overview AS
SELECT
    ln.slug AS niche_slug,
    ln.name AS niche_name,
    COUNT(DISTINCT lc.id) AS total_companies,
    COUNT(DISTINCT lct.id) AS total_contacts,
    AVG(lc.quality_score) AS avg_company_score,
    AVG(lct.quality_score) AS avg_contact_score,
    COUNT(DISTINCT lc.id) FILTER (WHERE lc.quality_score >= 70) AS high_quality_companies,
    COUNT(DISTINCT lct.id) FILTER (WHERE lct.email_status = 'valid') AS verified_emails,
    COUNT(DISTINCT lct.id) FILTER (WHERE lct.is_decision_maker = true) AS decision_makers
FROM lead_niches ln
LEFT JOIN lead_companies lc ON lc.niche_id = ln.id
LEFT JOIN lead_contacts lct ON lct.company_id = lc.id
GROUP BY ln.id, ln.slug, ln.name;

-- View for recent collection runs
CREATE OR REPLACE VIEW recent_collection_runs AS
SELECT
    lcr.id,
    ln.slug AS niche_slug,
    lcr.status,
    lcr.companies_found,
    lcr.contacts_found,
    lcr.companies_new,
    lcr.duplicates_skipped,
    lcr.errors,
    lcr.duration_seconds,
    lcr.started_at,
    lcr.completed_at,
    lcr.created_at
FROM lead_collection_runs lcr
LEFT JOIN lead_niches ln ON ln.id = lcr.niche_id
ORDER BY lcr.created_at DESC
LIMIT 100;

-- Migration tracking
INSERT INTO schema_migrations (version, name) VALUES (2, 'leads_enrichment')
ON CONFLICT (version) DO NOTHING;
