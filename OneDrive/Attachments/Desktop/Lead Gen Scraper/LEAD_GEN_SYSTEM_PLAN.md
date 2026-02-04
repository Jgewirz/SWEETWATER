# Custom High-Quality Lead Generation System

## Current Problem

The current system just calls Apify scrapers and hopes for the best. This is:
- Expensive (paying per API call)
- Unreliable (dependent on third-party actors)
- Low quality (no filtering, no scoring)
- Limited sources (only LinkedIn)

## Vision

Build a **multi-source intelligence system** that:
1. Finds REAL decision-makers from multiple sources
2. Discovers and VERIFIES their email addresses
3. Scores leads based on quality signals
4. Enriches with intent data
5. Outputs cold-email-ready contacts

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                     LEAD GENERATION ENGINE                          │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐          │
│  │   COMPANY    │───▶│   EMPLOYEE   │───▶│    EMAIL     │          │
│  │   DISCOVERY  │    │   DISCOVERY  │    │   DISCOVERY  │          │
│  └──────────────┘    └──────────────┘    └──────────────┘          │
│         │                   │                   │                   │
│         ▼                   ▼                   ▼                   │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐          │
│  │   Multiple   │    │   Multiple   │    │   Multiple   │          │
│  │   Sources    │    │   Sources    │    │   Methods    │          │
│  └──────────────┘    └──────────────┘    └──────────────┘          │
│                                                                     │
│                    ┌──────────────────┐                             │
│                    │   VERIFICATION   │                             │
│                    │   & SCORING      │                             │
│                    └──────────────────┘                             │
│                             │                                       │
│                             ▼                                       │
│                    ┌──────────────────┐                             │
│                    │  VERIFIED LEADS  │                             │
│                    │  (Ready for      │                             │
│                    │   cold email)    │                             │
│                    └──────────────────┘                             │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Phase 1: Multi-Source Company Discovery

### 1.1 Industry Directories (FREE/Low Cost)
- **Clutch.co** - Marketing agencies with reviews, pricing, team size
- **DesignRush** - Creative agencies with portfolios
- **Agency Spotter** - Agencies by specialty
- **G2** - Software companies with reviews
- **Capterra** - Software with buyer intent
- **BuiltWith** - Companies using specific tech stacks

### 1.2 Business Databases (API Cost)
- **Crunchbase** - Funding, size, leadership
- **PitchBook** - Investment data
- **ZoomInfo** - Company + contact data (expensive)
- **Apollo.io** - Company + email (freemium)
- **Clearbit** - Company enrichment

### 1.3 Public Sources (FREE - Custom Scrapers)
- **Google My Business** - Local businesses
- **Yellow Pages** - Business listings
- **Industry associations** - Member directories
- **Chamber of Commerce** - Business lists
- **State business registrations** - LLC/Corp filings

### 1.4 Intent-Based Discovery
- **Job boards** - Companies hiring = growing
- **Product Hunt** - New products launching
- **Press releases** - Company news
- **TechCrunch/news** - Funding announcements

---

## Phase 2: Employee/Decision-Maker Discovery

### 2.1 LinkedIn (Primary)
- Company employee pages
- Sales Navigator (if available)
- LinkedIn search API
- Profile scraping (Apify backup)

### 2.2 Company Websites (Custom Scraper)
```python
# Scrape these pages on every company website:
TEAM_PAGE_PATTERNS = [
    '/about', '/about-us', '/team', '/our-team',
    '/leadership', '/management', '/people',
    '/who-we-are', '/meet-the-team', '/staff',
    '/company', '/about/team', '/about/leadership'
]
```

### 2.3 Alternative Sources
- **Twitter/X** - Bio + company mention
- **GitHub** - Developers at company
- **Podcast appearances** - Executives speaking
- **Conference speakers** - Industry events
- **Webinar hosts** - Company representatives
- **Blog authors** - Content creators at company
- **Press quotes** - Executives in news

### 2.4 Decision-Maker Identification
```python
DECISION_MAKER_TITLES = {
    'high_priority': [
        'CEO', 'Founder', 'Owner', 'President',
        'CMO', 'Chief Marketing', 'VP Marketing',
        'Director of Marketing', 'Head of Marketing',
        'Growth', 'Demand Gen', 'Revenue'
    ],
    'medium_priority': [
        'Manager', 'Director', 'Head of',
        'Senior', 'Lead', 'Principal'
    ],
    'low_priority': [
        'Coordinator', 'Specialist', 'Associate',
        'Assistant', 'Junior', 'Intern'
    ]
}
```

---

## Phase 3: Email Discovery Engine

### 3.1 Pattern Generation (FREE)
```python
# Common email patterns to test
PATTERNS = [
    '{first}@{domain}',           # john@company.com
    '{first}.{last}@{domain}',    # john.doe@company.com
    '{f}{last}@{domain}',         # jdoe@company.com
    '{first}{l}@{domain}',        # johnd@company.com
    '{first}_{last}@{domain}',    # john_doe@company.com
    '{last}.{first}@{domain}',    # doe.john@company.com
    '{first}{last}@{domain}',     # johndoe@company.com
    '{f}.{last}@{domain}',        # j.doe@company.com
]
```

### 3.2 Pattern Learning
```python
# If we find ONE verified email, learn the pattern for that domain
def learn_domain_pattern(verified_email, first, last, domain):
    """
    Given: john.doe@company.com, John, Doe, company.com
    Learn: Pattern is {first}.{last}@{domain}
    Apply to all other employees at company.com
    """
    pass
```

### 3.3 Email Verification (Multi-Layer)
```
Layer 1: Syntax Check (instant, free)
    └─▶ Layer 2: MX Record Check (instant, free)
            └─▶ Layer 3: SMTP RCPT TO Check (slow, free, may be blocked)
                    └─▶ Layer 4: Catch-all Detection (free)
                            └─▶ Layer 5: API Verification (paid, high accuracy)
```

### 3.4 Verification APIs (Paid Fallback)
| Provider | Cost | Accuracy | Speed |
|----------|------|----------|-------|
| NeverBounce | $0.003/email | 98% | Fast |
| ZeroBounce | $0.004/email | 98% | Fast |
| Hunter.io | $0.01/email | 95% | Fast |
| Clearbit | $0.05/email | 99% | Fast |
| Debounce | $0.002/email | 97% | Fast |

### 3.5 Website Email Scraping
```python
# Scrape emails directly from websites
EMAIL_SOURCES = [
    'Contact page mailto: links',
    'Footer email addresses',
    'Team page emails',
    'About page emails',
    'Privacy policy emails',
    'Press/media contact emails',
    'Job posting contact emails',
]
```

---

## Phase 4: Lead Scoring & Enrichment

### 4.1 Lead Quality Score (0-100)
```python
def calculate_lead_score(contact):
    score = 0

    # Email confidence
    if contact.email_verified_smtp: score += 30
    elif contact.email_verified_mx: score += 15

    # Title relevance
    if contact.is_decision_maker: score += 25
    elif contact.is_manager: score += 15

    # Data completeness
    if contact.has_linkedin: score += 10
    if contact.has_phone: score += 5
    if contact.has_photo: score += 5

    # Company signals
    if contact.company.has_funding: score += 10
    if contact.company.is_hiring: score += 5
    if contact.company.has_tech_stack_match: score += 10

    return score
```

### 4.2 Intent Signals
- **Hiring signals** - Job posts for marketing roles
- **Technology signals** - Using competitor or complementary tools
- **Growth signals** - Recent funding, new office, expanding
- **Content signals** - Publishing about relevant topics
- **Event signals** - Attending industry conferences

### 4.3 Company Enrichment
- Revenue estimates
- Employee count
- Industry classification
- Technology stack
- Social media presence
- News mentions

---

## Phase 5: Custom Scrapers to Build

### 5.1 Website Team Page Scraper
```python
class TeamPageScraper:
    """
    Scrapes team/about pages to find real employee names.
    Uses Playwright for JavaScript-rendered pages.
    """

    async def scrape(self, domain):
        # 1. Find team page URL
        # 2. Extract names + titles + photos
        # 3. Match with LinkedIn profiles
        # 4. Return structured employee data
        pass
```

### 5.2 Clutch.co Scraper
```python
class ClutchScraper:
    """
    Scrapes Clutch.co for agency data.
    Includes: company info, reviews, team size, pricing.
    """

    def scrape_agencies(self, category, location):
        # 1. Search by category + location
        # 2. Extract company profiles
        # 3. Get contact information
        # 4. Return enriched company data
        pass
```

### 5.3 Google Maps Scraper
```python
class GoogleMapsScraper:
    """
    Scrapes Google Maps for local businesses.
    Includes: name, address, phone, website, reviews.
    """

    def scrape_businesses(self, query, location):
        # 1. Search Google Maps
        # 2. Extract business listings
        # 3. Get website URLs
        # 4. Return business data
        pass
```

### 5.4 Job Board Intent Scraper
```python
class JobBoardScraper:
    """
    Scrapes job boards for hiring signals.
    Companies hiring = growing = good leads.
    """

    def find_hiring_companies(self, role_keywords, industry):
        # 1. Search Indeed/LinkedIn Jobs
        # 2. Extract company names
        # 3. Filter by relevance
        # 4. Return companies with hiring intent
        pass
```

---

## Phase 6: Technology Stack

### 6.1 Core Infrastructure
```
- Python 3.11+ (async/await)
- PostgreSQL (Neon) - main database
- Redis - caching, rate limiting, queues
- Playwright - JavaScript rendering
- httpx - async HTTP client
- BeautifulSoup4 - HTML parsing
```

### 6.2 API Integrations
```
FREE:
- SMTP verification (custom)
- MX record lookup (dnspython)
- Website scraping (Playwright)
- Google search (serpapi or custom)

PAID (as needed):
- Apify (backup scrapers)
- Hunter.io (email finding)
- Clearbit (enrichment)
- Apollo.io (contacts)
- NeverBounce (verification)
```

### 6.3 Rate Limiting & Stealth
```python
RATE_LIMITS = {
    'linkedin': '50/hour',      # Very careful
    'google': '100/hour',       # Use proxies
    'websites': '1/second',     # Per domain
    'smtp': '10/minute',        # Per mail server
}

STEALTH_MEASURES = [
    'Rotating residential proxies',
    'Random user agents',
    'Human-like delays',
    'Session management',
    'CAPTCHA solving (2captcha)',
]
```

---

## Phase 7: Implementation Priority

### Week 1: Core Infrastructure
- [ ] Database schema for multi-source data
- [ ] Rate limiter and proxy manager
- [ ] Email verification engine (SMTP + MX)
- [ ] Pattern learning system

### Week 2: Website Scrapers
- [ ] Team page scraper (Playwright)
- [ ] Contact page email extractor
- [ ] Company metadata extractor

### Week 3: Directory Scrapers
- [ ] Clutch.co scraper
- [ ] Google Maps scraper
- [ ] Industry directory scrapers

### Week 4: Enrichment & Scoring
- [ ] Lead scoring algorithm
- [ ] Intent signal detection
- [ ] Company enrichment
- [ ] Export/integration

---

## Phase 8: Output Format

### Verified Lead Format
```json
{
  "contact": {
    "first_name": "John",
    "last_name": "Doe",
    "email": "john.doe@company.com",
    "email_verified": true,
    "email_confidence": 95,
    "title": "VP of Marketing",
    "linkedin_url": "linkedin.com/in/johndoe",
    "phone": "+1-555-123-4567"
  },
  "company": {
    "name": "Acme Corp",
    "domain": "acme.com",
    "industry": "Marketing Agency",
    "size": "50-100",
    "revenue": "$5M-$10M",
    "location": "New York, NY",
    "tech_stack": ["HubSpot", "Salesforce"],
    "funding": "$2M Series A"
  },
  "signals": {
    "is_hiring": true,
    "recent_funding": true,
    "decision_maker": true,
    "lead_score": 87
  },
  "sources": [
    "linkedin",
    "clutch",
    "company_website"
  ]
}
```

---

## Cost Analysis

### Free Methods
| Method | Cost | Volume | Quality |
|--------|------|--------|---------|
| SMTP verification | $0 | Unlimited* | Medium |
| MX lookup | $0 | Unlimited | Low |
| Website scraping | $0 | Unlimited | High |
| Pattern generation | $0 | Unlimited | Medium |

### Paid Methods (when needed)
| Method | Cost | Volume | Quality |
|--------|------|--------|---------|
| Apify | ~$0.01/contact | 10k/mo | Medium |
| Hunter.io | ~$0.03/email | 500/mo free | High |
| NeverBounce | ~$0.003/email | Pay as go | High |
| Clearbit | ~$0.10/contact | Expensive | Very High |

### Estimated Costs
- **1,000 leads/month**: ~$10-30 (mostly free methods)
- **10,000 leads/month**: ~$50-150 (mix of free + paid)
- **100,000 leads/month**: ~$300-500 (bulk rates)

---

## Success Metrics

1. **Email Deliverability**: >90% verified emails should deliver
2. **Decision Maker Rate**: >50% of contacts should be managers+
3. **Data Completeness**: >80% with email + LinkedIn + title
4. **Cost per Lead**: <$0.05 for verified, enriched lead
5. **Processing Speed**: 1,000+ leads/hour

---

## Next Steps

1. **Approve this plan** - Confirm priorities
2. **Build core infrastructure** - DB schema, rate limiter
3. **Implement email verification** - SMTP + pattern learning
4. **Build website scraper** - Team pages, contact pages
5. **Add directory scrapers** - Clutch, Google Maps
6. **Implement lead scoring** - Quality + intent signals
7. **Test and iterate** - Real-world validation
