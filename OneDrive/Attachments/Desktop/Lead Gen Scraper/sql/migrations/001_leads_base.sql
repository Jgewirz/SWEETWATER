-- Migration 001: Leads Finder Base Schema
-- Creates core tables for lead storage with niche customization

-- Schema migrations tracking
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TIMESTAMPTZ DEFAULT NOW()
);

-- Niche configurations (e.g., local_services, agencies, ecommerce)
CREATE TABLE IF NOT EXISTS lead_niches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    search_keywords JSONB NOT NULL DEFAULT '[]',
    excluded_keywords JSONB NOT NULL DEFAULT '[]',
    business_types JSONB NOT NULL DEFAULT '[]',
    target_roles JSONB NOT NULL DEFAULT '[]',
    locations JSONB NOT NULL DEFAULT '[]',
    scoring_weights JSONB NOT NULL DEFAULT '{}',
    enrichment_config JSONB NOT NULL DEFAULT '{}',
    sources_config JSONB NOT NULL DEFAULT '{}',
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Data sources configuration
CREATE TABLE IF NOT EXISTS lead_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK(source_type IN ('scraper', 'api', 'directory', 'social', 'apify')),
    apify_actor_id TEXT,
    config JSONB NOT NULL DEFAULT '{}',
    rate_limit_per_minute INTEGER DEFAULT 60,
    rate_limit_per_hour INTEGER DEFAULT 1000,
    priority INTEGER DEFAULT 1,
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Companies table (parent entity for contacts)
CREATE TABLE IF NOT EXISTS lead_companies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    niche_id UUID REFERENCES lead_niches(id) ON DELETE SET NULL,

    -- Core company info
    name TEXT NOT NULL,
    domain TEXT,
    website TEXT,
    phone TEXT,
    email TEXT,

    -- Location
    address TEXT,
    city TEXT,
    state TEXT,
    country TEXT DEFAULT 'USA',
    postal_code TEXT,
    latitude DECIMAL(10, 8),
    longitude DECIMAL(11, 8),

    -- Business info
    industry TEXT,
    sub_industry TEXT,
    employee_count_range TEXT,
    revenue_range TEXT,
    founded_year INTEGER,
    business_type TEXT,

    -- Social presence
    linkedin_url TEXT,
    facebook_url TEXT,
    twitter_url TEXT,
    instagram_url TEXT,

    -- Ratings/Reviews
    google_rating DECIMAL(2, 1),
    google_review_count INTEGER,
    yelp_rating DECIMAL(2, 1),
    yelp_review_count INTEGER,

    -- Tech stack (for ecommerce/SaaS niches)
    technologies JSONB DEFAULT '[]',

    -- Metadata
    raw_data JSONB DEFAULT '{}',
    enrichment_data JSONB DEFAULT '{}',

    -- Deduplication
    fingerprint TEXT NOT NULL,

    -- Quality
    quality_score INTEGER DEFAULT 0 CHECK(quality_score >= 0 AND quality_score <= 100),
    is_verified BOOLEAN DEFAULT false,
    verification_date TIMESTAMPTZ,

    -- Status
    status TEXT DEFAULT 'new' CHECK(status IN ('new', 'enriched', 'verified', 'exported', 'invalid')),

    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),

    CONSTRAINT unique_company_fingerprint UNIQUE(fingerprint)
);

-- Contacts/Leads table (individual people)
CREATE TABLE IF NOT EXISTS lead_contacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id UUID REFERENCES lead_companies(id) ON DELETE CASCADE,
    source_id UUID REFERENCES lead_sources(id) ON DELETE SET NULL,

    -- Contact info
    first_name TEXT,
    last_name TEXT,
    full_name TEXT,
    job_title TEXT,
    department TEXT,
    seniority_level TEXT CHECK(seniority_level IN ('C-Level', 'VP', 'Director', 'Manager', 'Staff', 'Unknown')),

    -- Communication
    email TEXT,
    email_status TEXT DEFAULT 'unknown' CHECK(email_status IN ('unknown', 'valid', 'invalid', 'catch-all', 'disposable')),
    email_verified_at TIMESTAMPTZ,
    phone TEXT,
    phone_type TEXT CHECK(phone_type IN ('unknown', 'mobile', 'landline', 'voip')),
    phone_status TEXT DEFAULT 'unknown' CHECK(phone_status IN ('unknown', 'valid', 'invalid')),
    phone_verified_at TIMESTAMPTZ,

    -- Social
    linkedin_url TEXT,
    twitter_handle TEXT,

    -- Metadata
    raw_data JSONB DEFAULT '{}',
    enrichment_data JSONB DEFAULT '{}',

    -- Deduplication
    fingerprint TEXT NOT NULL,

    -- Quality
    quality_score INTEGER DEFAULT 0 CHECK(quality_score >= 0 AND quality_score <= 100),
    is_decision_maker BOOLEAN DEFAULT false,

    -- Status
    status TEXT DEFAULT 'new' CHECK(status IN ('new', 'enriched', 'verified', 'exported', 'invalid')),

    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),

    CONSTRAINT unique_contact_fingerprint UNIQUE(fingerprint)
);

-- Collection runs tracking
CREATE TABLE IF NOT EXISTS lead_collection_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    niche_id UUID REFERENCES lead_niches(id) ON DELETE SET NULL,

    -- Run info
    status TEXT DEFAULT 'pending' CHECK(status IN ('pending', 'running', 'completed', 'failed', 'cancelled')),
    triggered_by TEXT DEFAULT 'api',

    -- Configuration used
    search_config JSONB NOT NULL DEFAULT '{}',
    source_ids UUID[],

    -- Results
    companies_found INTEGER DEFAULT 0,
    contacts_found INTEGER DEFAULT 0,
    companies_new INTEGER DEFAULT 0,
    companies_updated INTEGER DEFAULT 0,
    duplicates_skipped INTEGER DEFAULT 0,
    errors INTEGER DEFAULT 0,

    -- Timing
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    duration_seconds INTEGER,

    -- Error tracking
    error_log JSONB DEFAULT '[]',

    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Source attribution (which source found which lead)
CREATE TABLE IF NOT EXISTS lead_source_attribution (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id UUID REFERENCES lead_companies(id) ON DELETE CASCADE,
    contact_id UUID REFERENCES lead_contacts(id) ON DELETE CASCADE,
    source_id UUID REFERENCES lead_sources(id) ON DELETE SET NULL,
    collection_run_id UUID REFERENCES lead_collection_runs(id) ON DELETE SET NULL,

    source_url TEXT,
    source_rank INTEGER,
    scraped_at TIMESTAMPTZ DEFAULT NOW(),

    CONSTRAINT at_least_one_entity CHECK (company_id IS NOT NULL OR contact_id IS NOT NULL)
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_companies_niche ON lead_companies(niche_id);
CREATE INDEX IF NOT EXISTS idx_companies_domain ON lead_companies(domain) WHERE domain IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_companies_city_state ON lead_companies(city, state);
CREATE INDEX IF NOT EXISTS idx_companies_quality ON lead_companies(quality_score DESC);
CREATE INDEX IF NOT EXISTS idx_companies_status ON lead_companies(status);
CREATE INDEX IF NOT EXISTS idx_companies_fingerprint ON lead_companies(fingerprint);
CREATE INDEX IF NOT EXISTS idx_companies_created ON lead_companies(created_at DESC);

CREATE INDEX IF NOT EXISTS idx_contacts_company ON lead_contacts(company_id);
CREATE INDEX IF NOT EXISTS idx_contacts_email ON lead_contacts(email) WHERE email IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_contacts_seniority ON lead_contacts(seniority_level);
CREATE INDEX IF NOT EXISTS idx_contacts_quality ON lead_contacts(quality_score DESC);
CREATE INDEX IF NOT EXISTS idx_contacts_fingerprint ON lead_contacts(fingerprint);
CREATE INDEX IF NOT EXISTS idx_contacts_decision_maker ON lead_contacts(is_decision_maker) WHERE is_decision_maker = true;

CREATE INDEX IF NOT EXISTS idx_runs_niche ON lead_collection_runs(niche_id);
CREATE INDEX IF NOT EXISTS idx_runs_status ON lead_collection_runs(status);
CREATE INDEX IF NOT EXISTS idx_runs_created ON lead_collection_runs(created_at DESC);

CREATE INDEX IF NOT EXISTS idx_attribution_company ON lead_source_attribution(company_id);
CREATE INDEX IF NOT EXISTS idx_attribution_contact ON lead_source_attribution(contact_id);
CREATE INDEX IF NOT EXISTS idx_attribution_source ON lead_source_attribution(source_id);

-- Full text search on company names
CREATE INDEX IF NOT EXISTS idx_companies_name_search ON lead_companies
    USING gin(to_tsvector('english', name));

-- Auto-update updated_at trigger
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

DROP TRIGGER IF EXISTS update_lead_companies_updated_at ON lead_companies;
CREATE TRIGGER update_lead_companies_updated_at
    BEFORE UPDATE ON lead_companies
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS update_lead_contacts_updated_at ON lead_contacts;
CREATE TRIGGER update_lead_contacts_updated_at
    BEFORE UPDATE ON lead_contacts
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS update_lead_niches_updated_at ON lead_niches;
CREATE TRIGGER update_lead_niches_updated_at
    BEFORE UPDATE ON lead_niches
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Seed default data sources
INSERT INTO lead_sources (slug, name, source_type, apify_actor_id, config, rate_limit_per_minute, priority) VALUES
    ('google_maps', 'Google Maps', 'apify', 'apify/google-maps-scraper', '{"maxResults": 100}', 30, 1),
    ('yelp', 'Yelp Business', 'apify', 'jupri/yelp-scraper', '{"maxResults": 100}', 30, 2),
    ('linkedin_company', 'LinkedIn Companies', 'apify', 'curious_coder/linkedin-company-scraper', '{}', 20, 3),
    ('website_scraper', 'Website Contact Scraper', 'apify', 'apify/contact-info-scraper', '{}', 60, 4)
ON CONFLICT (slug) DO NOTHING;

-- Migration tracking
INSERT INTO schema_migrations (version, name) VALUES (1, 'leads_base_schema')
ON CONFLICT (version) DO NOTHING;
