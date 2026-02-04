# Lead Generation System - Optimized Structure

## Before (Scattered Scripts)
```
run.py
run_enrichment.py
run_full_enrichment.py
run_fast_enrichment.py
run_linkedin_enrichment.py
run_linkedin_v2.py
linkedin_final.py
verify_real_emails.py
find_real_contacts.py
check_verified.py
export_verified.py
run_intent_detection.py
```

## After (Unified CLI)
```
leadgen.py                          # Single entry point

lead_gen_scraper/
├── core/                           # NEW: Shared components
│   ├── __init__.py
│   ├── models.py                   # Unified data models
│   ├── config.py                   # Centralized configuration
│   └── logging.py                  # Consistent logging
│
├── cli/                            # NEW: Command-line interface
│   ├── __init__.py
│   ├── main.py                     # Click CLI definition
│   └── commands/
│       ├── __init__.py
│       ├── scrape.py               # Scraping commands
│       ├── enrich.py               # Email enrichment
│       ├── intent.py               # Intent detection
│       ├── export.py               # Export commands
│       └── status.py               # Status/init commands
│
├── intent/                         # Intent detection module
│   ├── __init__.py
│   ├── detector.py                 # Main intent detector
│   ├── job_scraper.py              # Hiring signal detection
│   ├── news_scraper.py             # News/funding detection
│   └── tech_detector.py            # Tech stack detection
│
├── enrichment/                     # Email enrichment
│   ├── __init__.py
│   ├── email_verifier.py           # SMTP verification
│   ├── pattern_generator.py        # Email pattern generation
│   └── waterfall.py                # Multi-source enrichment
│
├── collectors/                     # Data collection
│   ├── __init__.py
│   ├── base.py                     # Base collector class
│   ├── apify_base.py               # Apify wrapper
│   ├── linkedin.py                 # LinkedIn scraping
│   ├── linkedin_employees.py       # Employee scraping
│   └── ...
│
├── validation/                     # Data validation
│   ├── __init__.py
│   ├── scorer.py
│   ├── normalizer.py
│   └── deduplicator.py
│
└── lib/                            # Utilities
    ├── settings.py
    ├── db.py
    └── ...
```

## CLI Usage

### Status
```bash
python leadgen.py status            # Show database stats
python leadgen.py init              # Initialize database
```

### Scraping
```bash
python leadgen.py scrape linkedin -n 10 --verify-emails
python leadgen.py scrape websites -n 10
```

### Intent Detection
```bash
python leadgen.py intent detect -n 20 --min-score 25
python leadgen.py intent hiring -n 20
```

### Email Enrichment
```bash
python leadgen.py enrich emails -n 100 --verify
python leadgen.py enrich emails -n 100 --pattern-only
```

### Export
```bash
python leadgen.py export csv -o leads.csv
python leadgen.py export csv -o verified.csv --verified-only
python leadgen.py export csv -o hot-leads.csv --min-score 50
```

### Options
```bash
python leadgen.py --debug status    # Enable debug logging
python leadgen.py --quiet intent detect  # Minimal output
```

## Core Models

### Company
- Identity: id, name, domain
- Business: industry, employee_count, revenue_range
- Location: address, city, state, country
- Contact: phone, email, website, linkedin_url
- Intent: IntentData (score, level, signals)
- Scoring: lead_score (0-100)

### Contact
- Identity: first_name, last_name, full_name
- Work: job_title, department, seniority
- Contact: email, phone, linkedin_url
- Verification: EmailVerification
- Scoring: contact_score, is_decision_maker

### IntentData
- Score: 0-100 intent score
- Level: HOT, WARM, LUKEWARM, COLD
- Signals: hiring_jobs, has_funding, technologies
- Opportunity: primary_opportunity, messaging_angles

### EmailVerification
- Status: is_valid, confidence
- Checks: syntax_valid, mx_valid, smtp_valid
- Flags: is_catchall, is_disposable
- Level: VERIFIED, LIKELY, POSSIBLE, GUESS, INVALID

## Configuration

All settings via environment variables:

```bash
# Required
DATABASE_URL=postgresql://...
APIFY_API_TOKEN=apify_api_...

# Optional
REDIS_URL=redis://localhost:6379/0
HUNTER_API_KEY=...
LOG_LEVEL=INFO
DEBUG=false
```

## Old Scripts to Remove

These can be safely deleted (functionality now in CLI):
- run_enrichment.py
- run_full_enrichment.py
- run_fast_enrichment.py
- run_linkedin_enrichment.py
- run_linkedin_v2.py
- linkedin_final.py
- verify_real_emails.py
- find_real_contacts.py
- check_verified.py
- export_verified.py
- run_intent_detection.py
