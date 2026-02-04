"""
Enrichment Commands - Email discovery and verification.
"""
import asyncio
import asyncpg
from typing import Optional

from lead_gen_scraper.core.config import Config
from lead_gen_scraper.core.logging import get_logger, ProgressLogger
from lead_gen_scraper.enrichment import WaterfallEnrichmentEngine, EnrichmentInput
from lead_gen_scraper.enrichment.email_verifier import EmailVerifier
from lead_gen_scraper.enrichment.pattern_generator import generate_email_permutations

logger = get_logger(__name__)


async def run_email_enrichment(
    max_contacts: int,
    verify: bool,
    pattern_only: bool,
    config: Config,
) -> None:
    """Find and verify emails for contacts."""
    logger.info("=" * 60)
    logger.info("EMAIL ENRICHMENT")
    logger.info("=" * 60)

    conn = await asyncpg.connect(config.database.url)

    # Get contacts without verified emails
    contacts = await conn.fetch('''
        SELECT c.id, c.first_name, c.last_name, c.email, c.email_confidence,
               comp.domain, comp.name as company_name
        FROM lead_contacts c
        JOIN lead_companies comp ON c.company_id = comp.id
        WHERE comp.domain IS NOT NULL
        AND (c.email IS NULL OR c.email_confidence < 0.9)
        ORDER BY c.created_at DESC
        LIMIT $1
    ''', max_contacts)

    logger.info(f"Enriching {len(contacts)} contacts...")

    if pattern_only:
        await _run_pattern_enrichment(conn, contacts, verify)
    else:
        await _run_waterfall_enrichment(conn, contacts, verify)

    # Stats
    verified = await conn.fetchval('''
        SELECT COUNT(*) FROM lead_contacts
        WHERE email_confidence >= 0.9
    ''')
    logger.info(f"Total verified contacts: {verified}")

    await conn.close()


async def _run_pattern_enrichment(conn, contacts: list, verify: bool) -> None:
    """Pattern-based email enrichment."""
    from lead_gen_scraper.enrichment.email_verifier import smtp_check, get_mx_records

    progress = ProgressLogger(__name__, len(contacts))
    enriched = 0

    for contact in contacts:
        first = contact['first_name']
        last = contact['last_name']
        domain = contact['domain']

        # Generate patterns
        patterns = generate_email_permutations(first, last, domain)

        email = None
        confidence = 0.3

        if verify:
            # Try to verify each pattern
            mx_records = await get_mx_records(domain, timeout=5.0)

            if mx_records:
                for pattern in patterns[:8]:
                    test_email = pattern['email']
                    smtp_valid, _ = await smtp_check(test_email, mx_records[0], timeout=10.0)

                    if smtp_valid is True:
                        email = test_email
                        confidence = 0.95
                        break

        if not email and patterns:
            # Use best guess
            email = patterns[0]['email']
            confidence = 0.4

        if email:
            await conn.execute('''
                UPDATE lead_contacts
                SET email = $1, email_confidence = $2, email_source = $3, updated_at = NOW()
                WHERE id = $4
            ''', email, confidence, 'pattern' if confidence < 0.9 else 'smtp_verified', contact['id'])

            enriched += 1
            progress.update(f"{first} {last}: {email} ({confidence*100:.0f}%)")
        else:
            progress.update(f"{first} {last}: No email found")

    progress.complete(f"Enriched {enriched} contacts")


async def _run_waterfall_enrichment(conn, contacts: list, verify: bool) -> None:
    """Full waterfall enrichment with multiple sources."""
    engine = WaterfallEnrichmentEngine(db=conn)
    progress = ProgressLogger(__name__, len(contacts))
    enriched = 0

    for contact in contacts:
        input_data = EnrichmentInput(
            first_name=contact['first_name'],
            last_name=contact['last_name'],
            company_domain=contact['domain'],
            company_name=contact['company_name'],
        )

        try:
            result = await engine.enrich(input_data)

            if result.email:
                await conn.execute('''
                    UPDATE lead_contacts
                    SET email = $1, email_confidence = $2, email_source = $3, updated_at = NOW()
                    WHERE id = $4
                ''', result.email, result.confidence, result.provider, contact['id'])

                enriched += 1
                progress.update(f"{contact['first_name']} {contact['last_name']}: {result.email}")
            else:
                progress.update(f"{contact['first_name']} {contact['last_name']}: No email")

        except Exception as e:
            logger.error(f"Error: {e}")

    progress.complete(f"Enriched {enriched} contacts")
