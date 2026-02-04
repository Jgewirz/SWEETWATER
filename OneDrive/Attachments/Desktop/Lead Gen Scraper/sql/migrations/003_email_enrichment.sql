-- Migration 003: Email Enrichment System
-- Adds employee discovery and email enrichment capabilities

-- Email patterns discovered per domain
CREATE TABLE IF NOT EXISTS lead_domain_patterns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    domain TEXT NOT NULL,
    pattern TEXT NOT NULL,  -- e.g., '{first}.{last}', '{f}{last}'
    pattern_name TEXT,      -- human readable: 'firstname.lastname'
    confidence DECIMAL(3,2) DEFAULT 0.50,
    sample_count INTEGER DEFAULT 0,
    verified_count INTEGER DEFAULT 0,
    last_verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(domain, pattern)
);

-- Enrichment providers configuration
CREATE TABLE IF NOT EXISTS lead_enrichment_providers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    provider_type TEXT NOT NULL CHECK(provider_type IN ('pattern', 'api', 'scraper', 'smtp')),
    api_key_env_var TEXT,
    base_url TEXT,
    cost_per_lookup DECIMAL(10,4) DEFAULT 0,
    priority INTEGER DEFAULT 100,
    success_rate DECIMAL(3,2) DEFAULT 0.50,
    total_lookups INTEGER DEFAULT 0,
    successful_lookups INTEGER DEFAULT 0,
    is_active BOOLEAN DEFAULT true,
    config JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Add enrichment tracking to contacts
ALTER TABLE lead_contacts
    ADD COLUMN IF NOT EXISTS email_source TEXT,
    ADD COLUMN IF NOT EXISTS email_confidence DECIMAL(3,2),
    ADD COLUMN IF NOT EXISTS email_verified_method TEXT,
    ADD COLUMN IF NOT EXISTS email_mx_valid BOOLEAN,
    ADD COLUMN IF NOT EXISTS email_smtp_valid BOOLEAN,
    ADD COLUMN IF NOT EXISTS email_is_catchall BOOLEAN,
    ADD COLUMN IF NOT EXISTS enrichment_attempts INTEGER DEFAULT 0,
    ADD COLUMN IF NOT EXISTS last_enrichment_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS linkedin_profile_url TEXT,
    ADD COLUMN IF NOT EXISTS linkedin_scraped_at TIMESTAMPTZ;

-- Add LinkedIn URL to companies
ALTER TABLE lead_companies
    ADD COLUMN IF NOT EXISTS linkedin_company_url TEXT,
    ADD COLUMN IF NOT EXISTS employees_scraped_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS employee_count INTEGER;

-- Enrichment request log for tracking and billing
CREATE TABLE IF NOT EXISTS lead_enrichment_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contact_id UUID REFERENCES lead_contacts(id) ON DELETE SET NULL,
    company_id UUID REFERENCES lead_companies(id) ON DELETE SET NULL,
    provider_id UUID REFERENCES lead_enrichment_providers(id) ON DELETE SET NULL,

    request_type TEXT NOT NULL CHECK(request_type IN (
        'email_find', 'email_verify', 'pattern_detect',
        'employee_scrape', 'contact_scrape', 'phone_find'
    )),

    -- Request details
    input_data JSONB,
    output_data JSONB,

    -- Results
    success BOOLEAN DEFAULT false,
    email_found TEXT,
    confidence DECIMAL(3,2),
    error_message TEXT,

    -- Cost tracking
    credits_used DECIMAL(10,4) DEFAULT 0,
    latency_ms INTEGER,

    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_domain_patterns_domain ON lead_domain_patterns(domain);
CREATE INDEX IF NOT EXISTS idx_domain_patterns_confidence ON lead_domain_patterns(confidence DESC);
CREATE INDEX IF NOT EXISTS idx_enrichment_log_contact ON lead_enrichment_log(contact_id);
CREATE INDEX IF NOT EXISTS idx_enrichment_log_company ON lead_enrichment_log(company_id);
CREATE INDEX IF NOT EXISTS idx_enrichment_log_created ON lead_enrichment_log(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_contacts_email_source ON lead_contacts(email_source) WHERE email_source IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_contacts_enrichment ON lead_contacts(last_enrichment_at) WHERE email IS NULL;

-- Seed default enrichment providers
INSERT INTO lead_enrichment_providers (slug, name, provider_type, priority, cost_per_lookup, config) VALUES
    ('pattern_generator', 'Email Pattern Generator', 'pattern', 10, 0, '{"max_permutations": 10}'),
    ('website_scraper', 'Website Contact Scraper', 'scraper', 20, 0.001, '{"actor_id": "vdrmota/contact-info-scraper"}'),
    ('linkedin_employees', 'LinkedIn Employees Scraper', 'scraper', 30, 0.01, '{"actor_id": "caprolok/linkedin-employees-scraper"}'),
    ('hunter_io', 'Hunter.io', 'api', 40, 0.03, '{"base_url": "https://api.hunter.io/v2"}'),
    ('abstract_api', 'Abstract API Verifier', 'api', 50, 0, '{"base_url": "https://emailvalidation.abstractapi.com/v1"}'),
    ('smtp_verifier', 'SMTP Verification', 'smtp', 60, 0, '{"timeout_seconds": 10}')
ON CONFLICT (slug) DO UPDATE SET
    name = EXCLUDED.name,
    provider_type = EXCLUDED.provider_type,
    priority = EXCLUDED.priority;

-- Trigger for updated_at
DROP TRIGGER IF EXISTS update_domain_patterns_updated_at ON lead_domain_patterns;
CREATE TRIGGER update_domain_patterns_updated_at
    BEFORE UPDATE ON lead_domain_patterns
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS update_enrichment_providers_updated_at ON lead_enrichment_providers;
CREATE TRIGGER update_enrichment_providers_updated_at
    BEFORE UPDATE ON lead_enrichment_providers
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- View for enrichment statistics
CREATE OR REPLACE VIEW lead_enrichment_stats AS
SELECT
    p.slug as provider,
    p.name as provider_name,
    p.provider_type,
    p.priority,
    COUNT(l.id) as total_requests,
    SUM(CASE WHEN l.success THEN 1 ELSE 0 END) as successful_requests,
    ROUND(AVG(CASE WHEN l.success THEN 1.0 ELSE 0.0 END) * 100, 2) as success_rate_pct,
    ROUND(SUM(l.credits_used)::numeric, 4) as total_credits_used,
    ROUND(AVG(l.latency_ms)::numeric, 0) as avg_latency_ms,
    MAX(l.created_at) as last_used_at
FROM lead_enrichment_providers p
LEFT JOIN lead_enrichment_log l ON p.id = l.provider_id
GROUP BY p.id, p.slug, p.name, p.provider_type, p.priority
ORDER BY p.priority;

-- Migration tracking
INSERT INTO schema_migrations (version, name) VALUES (3, 'email_enrichment_system')
ON CONFLICT (version) DO NOTHING;
