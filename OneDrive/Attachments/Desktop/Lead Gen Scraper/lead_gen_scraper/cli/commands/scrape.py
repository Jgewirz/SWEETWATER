"""
Scraping Commands - LinkedIn, websites, directories.
"""
import asyncio
import asyncpg
import csv
from typing import List, Optional

from apify_client import ApifyClient

from lead_gen_scraper.core.config import Config
from lead_gen_scraper.core.logging import get_logger, ProgressLogger
from lead_gen_scraper.enrichment import WaterfallEnrichmentEngine, EnrichmentInput
from lead_gen_scraper.enrichment.email_verifier import EmailVerifier, smtp_check, get_mx_records
from lead_gen_scraper.enrichment.pattern_generator import generate_email_permutations

logger = get_logger(__name__)


async def run_linkedin_scrape(
    max_companies: int,
    max_employees: int,
    verify_emails: bool,
    config: Config,
) -> None:
    """Scrape real employees from LinkedIn."""
    logger.info("=" * 60)
    logger.info("LINKEDIN EMPLOYEE SCRAPER")
    logger.info("=" * 60)

    conn = await asyncpg.connect(config.database.url)
    client = ApifyClient(config.apify.token)

    # Get companies with LinkedIn URLs
    companies = await conn.fetch('''
        SELECT id, name, domain, linkedin_company_url
        FROM lead_companies
        WHERE linkedin_company_url IS NOT NULL
        AND domain IS NOT NULL
        ORDER BY updated_at DESC
        LIMIT $1
    ''', max_companies)

    if not companies:
        # Find LinkedIn URLs first
        logger.info("No companies with LinkedIn URLs. Finding them...")
        companies = await _find_linkedin_urls(conn, client, max_companies)

    logger.info(f"Processing {len(companies)} companies...")

    all_contacts = []
    progress = ProgressLogger(__name__, len(companies))

    for company in companies:
        try:
            # Scrape employees
            employees = await _scrape_linkedin_employees(
                client,
                company['linkedin_company_url'],
                max_employees,
            )

            if not employees:
                progress.update(f"{company['name'][:40]} - No employees found")
                continue

            # Process each employee
            for emp in employees:
                first_name = emp.get('first_name', '')
                last_name = emp.get('last_name', '')
                title = emp.get('designation', '') or emp.get('title', '') or ''
                linkedin_url = emp.get('link', '') or emp.get('profileUrl', '')

                if not first_name or first_name == '-' or not last_name or last_name == '-':
                    continue

                if title == '-':
                    title = ''

                # Find email
                email = None
                confidence = 0

                if verify_emails and company['domain']:
                    email, confidence = await _find_verified_email(
                        first_name, last_name, company['domain']
                    )

                if email:
                    # Save to database
                    fingerprint = f"linkedin:{linkedin_url}" if linkedin_url else f"email:{email}"

                    await conn.execute('''
                        INSERT INTO lead_contacts (
                            company_id, first_name, last_name, full_name,
                            job_title, email, email_confidence, email_source,
                            linkedin_url, fingerprint
                        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                        ON CONFLICT (fingerprint) DO UPDATE SET
                            email = COALESCE(EXCLUDED.email, lead_contacts.email),
                            email_confidence = GREATEST(EXCLUDED.email_confidence, lead_contacts.email_confidence),
                            updated_at = NOW()
                    ''',
                        company['id'], first_name, last_name,
                        f"{first_name} {last_name}", title or None,
                        email, confidence / 100.0, 'smtp_verified',
                        linkedin_url or None, fingerprint,
                    )

                    all_contacts.append({
                        'company': company['name'],
                        'domain': company['domain'],
                        'first_name': first_name,
                        'last_name': last_name,
                        'title': title,
                        'email': email,
                        'confidence': confidence,
                        'linkedin': linkedin_url,
                    })

            progress.update(f"{company['name'][:40]} - {len(employees)} employees")

        except Exception as e:
            logger.error(f"Error processing {company['name']}: {e}")

    progress.complete("LinkedIn scraping complete")

    # Export
    if all_contacts:
        with open('linkedin_contacts.csv', 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'company', 'domain', 'first_name', 'last_name',
                'title', 'email', 'confidence', 'linkedin'
            ])
            writer.writeheader()
            writer.writerows(all_contacts)

        logger.info(f"Exported {len(all_contacts)} contacts to linkedin_contacts.csv")

    # Stats
    total = await conn.fetchval(
        "SELECT COUNT(*) FROM lead_contacts WHERE email_source = 'smtp_verified'"
    )
    logger.info(f"Total verified contacts in database: {total}")

    await conn.close()


async def _find_linkedin_urls(conn, client: ApifyClient, max_companies: int) -> List[dict]:
    """Find LinkedIn URLs for companies via Google search."""
    companies = await conn.fetch('''
        SELECT id, name, domain
        FROM lead_companies
        WHERE linkedin_company_url IS NULL
        AND domain IS NOT NULL
        ORDER BY RANDOM()
        LIMIT $1
    ''', max_companies)

    results = []

    for company in companies:
        search_name = company['name'].split(' - ')[0].split(' | ')[0][:50]
        query = f'site:linkedin.com/company "{search_name}"'

        try:
            run = client.actor("apify/google-search-scraper").call(
                run_input={
                    "queries": query,
                    "maxPagesPerQuery": 1,
                    "resultsPerPage": 3,
                },
                timeout_secs=60,
            )

            items = list(client.dataset(run["defaultDatasetId"]).iterate_items())

            for item in items:
                for result in item.get('organicResults', []):
                    url = result.get('url', '')
                    if 'linkedin.com/company/' in url:
                        linkedin_url = url.split('?')[0]

                        await conn.execute('''
                            UPDATE lead_companies
                            SET linkedin_company_url = $1, updated_at = NOW()
                            WHERE id = $2
                        ''', linkedin_url, company['id'])

                        results.append({
                            'id': company['id'],
                            'name': company['name'],
                            'domain': company['domain'],
                            'linkedin_company_url': linkedin_url,
                        })
                        break
                if results and results[-1]['id'] == company['id']:
                    break

        except Exception as e:
            logger.debug(f"Google search error: {e}")

    logger.info(f"Found {len(results)} LinkedIn URLs")
    return results


async def _scrape_linkedin_employees(
    client: ApifyClient,
    linkedin_url: str,
    max_employees: int,
) -> List[dict]:
    """Scrape employees from LinkedIn company page."""
    try:
        run = client.actor("caprolok/linkedin-employees-scraper").call(
            run_input={
                "companyUrls": [linkedin_url],
                "maxEmployeesPerCompany": max_employees,
            },
            timeout_secs=180,
        )

        return list(client.dataset(run["defaultDatasetId"]).iterate_items())

    except Exception as e:
        logger.debug(f"LinkedIn scrape error: {e}")
        return []


async def _find_verified_email(
    first_name: str,
    last_name: str,
    domain: str,
) -> tuple:
    """Find and verify email for a person."""
    patterns = generate_email_permutations(first_name, last_name, domain)

    for pattern in patterns[:10]:
        email = pattern['email']

        # Get MX records
        mx_records = await get_mx_records(domain, timeout=5.0)
        if not mx_records:
            continue

        # SMTP check
        smtp_valid, _ = await smtp_check(email, mx_records[0], timeout=10.0)

        if smtp_valid is True:
            # Check catch-all
            import random
            import string
            random_email = ''.join(random.choices(string.ascii_lowercase, k=15)) + f"@{domain}"
            catchall, _ = await smtp_check(random_email, mx_records[0], timeout=5.0)

            confidence = 60 if catchall else 95
            return email, confidence

    return None, 0


async def run_website_scrape(
    max_companies: int,
    pages: List[str],
    config: Config,
) -> None:
    """Scrape contact info from company websites."""
    logger.info("=" * 60)
    logger.info("WEBSITE CONTACT SCRAPER")
    logger.info("=" * 60)

    conn = await asyncpg.connect(config.database.url)

    companies = await conn.fetch('''
        SELECT id, name, domain
        FROM lead_companies
        WHERE domain IS NOT NULL
        ORDER BY RANDOM()
        LIMIT $1
    ''', max_companies)

    logger.info(f"Scraping {len(companies)} company websites...")

    # TODO: Implement website scraping
    logger.info("Website scraping not yet implemented")

    await conn.close()
