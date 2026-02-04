# Employee Email Enrichment Plan

## Research Summary

### The Problem
Generic company emails (info@, contact@, sales@) have low response rates (~1-5%). Personal employee emails (firstname.lastname@company.com) get 3-10x better engagement. Decision-maker emails are the gold standard for B2B lead generation.

### How Professional Tools Work

Based on research into Hunter.io, Apollo.io, Clearbit, and other leading platforms:

#### 1. Email Pattern Discovery
Companies use predictable email formats. The most common patterns are:
- `firstname.lastname@domain.com` (most common - ~60%)
- `flastname@domain.com` (first initial + last name - ~20%)
- `firstnamelastname@domain.com` (no separator - ~10%)
- `firstname@domain.com` (small companies - ~5%)
- `lastname.firstname@domain.com` (Europe/Asia - ~5%)

**Key Insight**: ~80% of Fortune 500 companies use multiple email patterns across departments.

#### 2. Multi-Layer Verification
Professional services verify emails through:
1. **Syntax Check** - Valid email format
2. **MX Record Lookup** - Domain can receive email
3. **SMTP Verification** - Server accepts the address (without sending)
4. **Catch-All Detection** - Identifies domains that accept any address
5. **Disposable Email Detection** - Filters temporary emails

#### 3. Waterfall Enrichment Strategy
Top performers use multiple data sources in sequence:
- Single provider: 30-60% match rate
- Waterfall (3-5 providers): 80-90% match rate

The strategy: Try Provider A → if no result → Try Provider B → if no result → Try Provider C...

---

## Architecture Plan

### Phase 1: Data Collection Layer

```
┌─────────────────────────────────────────────────────────────────────┐
│                    COMPANY DISCOVERY                                 │
│  (Current system - Google Maps, Yelp)                               │
│  Output: Company name, domain, website, address, phone              │
└─────────────────────────────┬───────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    EMPLOYEE DISCOVERY                                │
│                                                                      │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐     │
│  │ LinkedIn        │  │ Website Team    │  │ Social Media    │     │
│  │ Employees       │  │ Page Scraper    │  │ Profiles        │     │
│  │ Scraper         │  │                 │  │                 │     │
│  └────────┬────────┘  └────────┬────────┘  └────────┬────────┘     │
│           │                    │                    │               │
│           └────────────────────┼────────────────────┘               │
│                                │                                     │
│                                ▼                                     │
│  Output: Employee name, job title, department, LinkedIn URL         │
└─────────────────────────────┬───────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    EMAIL ENRICHMENT                                  │
│                                                                      │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │              WATERFALL ENRICHMENT ENGINE                     │   │
│  │                                                              │   │
│  │  Step 1: Pattern Discovery                                   │   │
│  │    - Check known patterns for domain                        │   │
│  │    - Generate email permutations                            │   │
│  │                                                              │   │
│  │  Step 2: Primary Verification (Free/Cheap)                  │   │
│  │    - Hunter.io Domain Search                                │   │
│  │    - Abstract API verification                              │   │
│  │                                                              │   │
│  │  Step 3: Secondary Verification (Paid)                      │   │
│  │    - Apollo.io lookup                                       │   │
│  │    - Clearbit/Breeze lookup                                 │   │
│  │                                                              │   │
│  │  Step 4: SMTP Verification                                  │   │
│  │    - MX record check                                        │   │
│  │    - SMTP handshake verification                            │   │
│  │                                                              │   │
│  └─────────────────────────────────────────────────────────────┘   │
│                                                                      │
│  Output: Verified email, confidence score, verification status      │
└─────────────────────────────────────────────────────────────────────┘
```

### Phase 2: Database Schema Extensions

```sql
-- Email patterns discovered per domain
CREATE TABLE lead_email_patterns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    domain TEXT NOT NULL,
    pattern TEXT NOT NULL,  -- e.g., '{first}.{last}', '{f}{last}'
    confidence DECIMAL(3,2),  -- 0.00 to 1.00
    sample_count INTEGER DEFAULT 0,
    verified_count INTEGER DEFAULT 0,
    discovered_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(domain, pattern)
);

-- Employee contacts with enrichment tracking
ALTER TABLE lead_contacts ADD COLUMN IF NOT EXISTS
    email_source TEXT,  -- 'linkedin', 'website', 'pattern_guess', 'hunter', 'apollo'
    email_confidence DECIMAL(3,2),
    email_verified_method TEXT,  -- 'smtp', 'api', 'manual'
    enrichment_attempts INTEGER DEFAULT 0,
    last_enrichment_at TIMESTAMPTZ;

-- Enrichment provider tracking
CREATE TABLE lead_enrichment_providers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    provider_type TEXT NOT NULL,  -- 'pattern', 'api', 'scraper'
    api_key_env_var TEXT,
    cost_per_lookup DECIMAL(10,4),
    priority INTEGER DEFAULT 100,
    success_rate DECIMAL(3,2),
    is_active BOOLEAN DEFAULT true,
    config JSONB DEFAULT '{}'
);

-- Enrichment request log
CREATE TABLE lead_enrichment_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contact_id UUID REFERENCES lead_contacts(id),
    provider_id UUID REFERENCES lead_enrichment_providers(id),
    request_type TEXT NOT NULL,  -- 'email_find', 'email_verify', 'phone_find'
    input_data JSONB,
    output_data JSONB,
    success BOOLEAN,
    credits_used DECIMAL(10,4),
    latency_ms INTEGER,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### Phase 3: Enrichment Providers (Waterfall Order)

| Priority | Provider | Type | Cost | Use Case |
|----------|----------|------|------|----------|
| 1 | Pattern Generator | Internal | Free | Generate email permutations |
| 2 | Website Scraper | Apify | ~$0.001/page | Scrape team pages |
| 3 | LinkedIn Employees | Apify | ~$0.01/profile | Get names + titles |
| 4 | Hunter.io | API | $0.03/lookup | Domain search + verify |
| 5 | Apollo.io | API | $0.05/lookup | Email + phone lookup |
| 6 | Abstract API | API | Free tier | Email verification |
| 7 | SMTP Check | Internal | Free | Final deliverability check |

### Phase 4: Implementation Components

#### 4.1 Email Pattern Generator
```python
# lead_gen_scraper/enrichment/pattern_generator.py

COMMON_PATTERNS = [
    '{first}.{last}',      # john.smith
    '{f}{last}',           # jsmith
    '{first}{last}',       # johnsmith
    '{first}_{last}',      # john_smith
    '{last}.{first}',      # smith.john
    '{first}',             # john (small companies)
    '{last}{f}',           # smithj
    '{f}.{last}',          # j.smith
    '{first}{l}',          # johns
]

def generate_email_permutations(first_name: str, last_name: str, domain: str) -> list:
    """Generate all possible email permutations for a person."""
    pass

def detect_pattern_from_samples(known_emails: list) -> str:
    """Analyze known emails to detect company pattern."""
    pass
```

#### 4.2 LinkedIn Employee Collector
```python
# lead_gen_scraper/collectors/linkedin_employees.py

class LinkedInEmployeeCollector(ApifyCollector):
    """Collect employees from LinkedIn company pages."""

    ACTOR_ID = "caprolok/linkedin-employees-scraper"

    async def get_employees(
        self,
        company_linkedin_url: str,
        max_employees: int = 50,
        title_filters: list = None,  # ['CEO', 'Founder', 'Director']
    ) -> List[CollectedContact]:
        pass
```

#### 4.3 Website Team Page Scraper
```python
# lead_gen_scraper/collectors/website_contacts.py

class WebsiteContactCollector(ApifyCollector):
    """Scrape team/about pages for employee contacts."""

    ACTOR_ID = "vdrmota/contact-info-scraper"

    async def scrape_team_page(
        self,
        website_url: str,
        crawl_depth: int = 2,
    ) -> List[CollectedContact]:
        pass
```

#### 4.4 Waterfall Enrichment Engine
```python
# lead_gen_scraper/enrichment/waterfall.py

class WaterfallEnrichmentEngine:
    """
    Sequential email enrichment through multiple providers.
    Stops when valid email is found.
    """

    def __init__(self, providers: List[EnrichmentProvider]):
        self.providers = sorted(providers, key=lambda p: p.priority)

    async def enrich_contact(
        self,
        first_name: str,
        last_name: str,
        company_domain: str,
        company_name: str = None,
        linkedin_url: str = None,
    ) -> EnrichmentResult:
        """
        Try each provider in sequence until email is found.
        """
        for provider in self.providers:
            if not provider.is_active:
                continue

            result = await provider.find_email(
                first_name=first_name,
                last_name=last_name,
                domain=company_domain,
            )

            if result.email and result.confidence > 0.7:
                # Verify with SMTP check
                is_valid = await self.verify_email(result.email)
                if is_valid:
                    return result

        return EnrichmentResult(email=None, confidence=0)
```

#### 4.5 Email Verification Service
```python
# lead_gen_scraper/enrichment/verifier.py

class EmailVerifier:
    """Multi-layer email verification."""

    async def verify(self, email: str) -> VerificationResult:
        # 1. Syntax check
        if not self._check_syntax(email):
            return VerificationResult(valid=False, reason='invalid_syntax')

        # 2. MX record check
        mx_records = await self._check_mx_records(email)
        if not mx_records:
            return VerificationResult(valid=False, reason='no_mx_records')

        # 3. SMTP verification (careful - can trigger rate limits)
        smtp_result = await self._smtp_check(email, mx_records[0])

        # 4. Check for catch-all domain
        is_catchall = await self._check_catchall(email)

        return VerificationResult(
            valid=smtp_result.accepted,
            is_catchall=is_catchall,
            confidence=self._calculate_confidence(smtp_result, is_catchall),
        )
```

---

## Implementation Roadmap

### Week 1: Foundation
- [ ] Add database schema extensions
- [ ] Implement email pattern generator
- [ ] Create base enrichment provider interface
- [ ] Add LinkedIn employees collector

### Week 2: Data Collection
- [ ] Integrate website contact scraper
- [ ] Build team page URL discovery
- [ ] Implement employee filtering (by title/seniority)
- [ ] Add contact deduplication

### Week 3: Email Enrichment
- [ ] Implement Hunter.io integration
- [ ] Add Abstract API for verification
- [ ] Build SMTP verification service
- [ ] Create waterfall engine

### Week 4: Integration & Testing
- [ ] Connect enrichment to collection pipeline
- [ ] Add enrichment API endpoints
- [ ] Build enrichment dashboard
- [ ] Performance testing & optimization

---

## API Integrations Required

### Free/Freemium APIs
1. **Abstract API** - Email verification (free tier: 100/month)
   - https://www.abstractapi.com/api/email-verification-validation-api

2. **Hunter.io** - Domain search (free tier: 25/month)
   - https://hunter.io/api

### Paid APIs (Optional)
3. **Apollo.io** - Full contact enrichment
   - https://www.apollo.io/

4. **Clearbit/Breeze** - Premium enrichment
   - https://clearbit.com/

### Apify Actors (Available)
- `caprolok/linkedin-employees-scraper` - LinkedIn employee extraction
- `vdrmota/contact-info-scraper` - Website contact scraping
- `scraper-engine/linkedin-company-employees-scraper` - Alternative LinkedIn scraper

---

## Expected Results

| Metric | Current | With Enrichment |
|--------|---------|-----------------|
| Companies with email | ~20% | ~60% |
| Employee emails found | 0% | ~70% |
| Decision-maker emails | 0% | ~40% |
| Email verification rate | N/A | 95%+ |
| Bounce rate | Unknown | <5% |

---

## Cost Analysis

### Per 1,000 Leads Enrichment

| Component | Cost |
|-----------|------|
| LinkedIn scraping (Apify) | ~$10 |
| Website scraping (Apify) | ~$2 |
| Hunter.io lookups | ~$30 |
| Email verification | ~$5 |
| **Total** | **~$47/1000 leads** |

With waterfall optimization (stopping at first success), actual cost is typically 40-60% lower.

---

## Sources

- [Waterfall Enrichment Guide - LeadDelta](https://leaddelta.com/waterfall-enrichment/)
- [Email Pattern Analysis - EmailSearch.io](https://emailsearch.io/p/email-pattern-analysis)
- [Hunter.io API Documentation](https://hunter.io/api)
- [Abstract API Email Verification](https://www.abstractapi.com/api/email-verification-validation-api)
- [LinkedIn Employees Scraper - Apify](https://apify.com/caprolok/linkedin-employees-scraper)
- [Contact Details Scraper - Apify](https://apify.com/vdrmota/contact-info-scraper)
- [B2B Cold Email Statistics 2025 - Martal](https://martal.ca/b2b-cold-email-statistics-lb/)
- [Clay Waterfall Enrichment](https://www.clay.com/waterfall-enrichment)
