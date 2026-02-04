"""
Export Commands - Export leads to various formats.
"""
import asyncio
import asyncpg
import csv
import json
from typing import Optional

from lead_gen_scraper.core.config import Config
from lead_gen_scraper.core.logging import get_logger

logger = get_logger(__name__)


async def run_csv_export(
    output_path: str,
    verified_only: bool,
    min_score: int,
    config: Config,
) -> None:
    """Export leads to CSV file."""
    logger.info("=" * 60)
    logger.info("EXPORTING LEADS TO CSV")
    logger.info("=" * 60)

    conn = await asyncpg.connect(config.database.url)

    # Build query
    conditions = []
    if verified_only:
        conditions.append("c.email_confidence >= 0.9")
    if min_score > 0:
        conditions.append(f"comp.intent_score >= {min_score}")

    where_clause = " AND ".join(conditions) if conditions else "1=1"

    query = f'''
        SELECT
            c.first_name, c.last_name, c.email, c.email_confidence,
            c.job_title, c.linkedin_url,
            comp.name as company, comp.domain, comp.phone as company_phone,
            comp.city, comp.state, comp.intent_score, comp.intent_level
        FROM lead_contacts c
        JOIN lead_companies comp ON c.company_id = comp.id
        WHERE {where_clause}
        ORDER BY comp.intent_score DESC NULLS LAST, c.email_confidence DESC
    '''

    contacts = await conn.fetch(query)

    logger.info(f"Found {len(contacts)} contacts to export")

    if contacts:
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([
                'First Name', 'Last Name', 'Email', 'Confidence',
                'Title', 'LinkedIn', 'Company', 'Domain',
                'Company Phone', 'City', 'State', 'Intent Score', 'Intent Level'
            ])

            for c in contacts:
                conf = int(c['email_confidence'] * 100) if c['email_confidence'] else 0
                writer.writerow([
                    c['first_name'], c['last_name'], c['email'], f"{conf}%",
                    c['job_title'] or '', c['linkedin_url'] or '',
                    c['company'], c['domain'],
                    c['company_phone'] or '', c['city'] or '', c['state'] or '',
                    c['intent_score'] or 0, c['intent_level'] or 'cold',
                ])

        logger.info(f"Exported to: {output_path}")

        # Stats
        verified = sum(1 for c in contacts if c['email_confidence'] and c['email_confidence'] >= 0.9)
        with_intent = sum(1 for c in contacts if c['intent_score'] and c['intent_score'] >= 25)

        logger.info(f"  Verified emails: {verified}")
        logger.info(f"  With intent signals: {with_intent}")
    else:
        logger.info("No contacts match the criteria")

    await conn.close()


async def run_json_export(
    output_path: str,
    config: Config,
) -> None:
    """Export leads to JSON file."""
    logger.info("Exporting to JSON...")

    conn = await asyncpg.connect(config.database.url)

    # Get companies with contacts
    companies = await conn.fetch('''
        SELECT
            comp.id, comp.name, comp.domain, comp.industry,
            comp.city, comp.state, comp.phone, comp.linkedin_url,
            comp.intent_score, comp.intent_level, comp.intent_signals
        FROM lead_companies comp
        WHERE comp.id IN (SELECT DISTINCT company_id FROM lead_contacts WHERE email IS NOT NULL)
        ORDER BY comp.intent_score DESC NULLS LAST
    ''')

    result = []

    for comp in companies:
        contacts = await conn.fetch('''
            SELECT first_name, last_name, email, email_confidence,
                   job_title, linkedin_url
            FROM lead_contacts
            WHERE company_id = $1 AND email IS NOT NULL
        ''', comp['id'])

        result.append({
            'company': {
                'name': comp['name'],
                'domain': comp['domain'],
                'industry': comp['industry'],
                'location': f"{comp['city'] or ''}, {comp['state'] or ''}".strip(', '),
                'phone': comp['phone'],
                'linkedin': comp['linkedin_url'],
            },
            'intent': {
                'score': comp['intent_score'] or 0,
                'level': comp['intent_level'] or 'cold',
                'signals': comp['intent_signals'] or {},
            },
            'contacts': [
                {
                    'name': f"{c['first_name']} {c['last_name']}",
                    'email': c['email'],
                    'confidence': int((c['email_confidence'] or 0) * 100),
                    'title': c['job_title'],
                    'linkedin': c['linkedin_url'],
                }
                for c in contacts
            ]
        })

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=2)

    logger.info(f"Exported {len(result)} companies to: {output_path}")

    await conn.close()
