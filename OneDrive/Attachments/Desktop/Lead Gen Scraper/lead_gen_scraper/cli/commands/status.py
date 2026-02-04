"""
Status Commands - Database stats and initialization.
"""
import asyncio
import asyncpg
from typing import Optional

from lead_gen_scraper.core.config import Config
from lead_gen_scraper.core.logging import get_logger

logger = get_logger(__name__)


async def run_status(config: Config) -> None:
    """Show database status and statistics."""
    logger.info("=" * 60)
    logger.info("LEAD GENERATION SYSTEM STATUS")
    logger.info("=" * 60)

    try:
        conn = await asyncpg.connect(config.database.url)

        # Companies
        total_companies = await conn.fetchval("SELECT COUNT(*) FROM lead_companies")
        with_domain = await conn.fetchval("SELECT COUNT(*) FROM lead_companies WHERE domain IS NOT NULL")
        with_linkedin = await conn.fetchval("SELECT COUNT(*) FROM lead_companies WHERE linkedin_company_url IS NOT NULL")
        with_intent = await conn.fetchval("SELECT COUNT(*) FROM lead_companies WHERE intent_score >= 25")

        logger.info("\nCOMPANIES:")
        logger.info(f"  Total:           {total_companies:,}")
        logger.info(f"  With domain:     {with_domain:,}")
        logger.info(f"  With LinkedIn:   {with_linkedin:,}")
        logger.info(f"  With intent:     {with_intent:,}")

        # Contacts
        total_contacts = await conn.fetchval("SELECT COUNT(*) FROM lead_contacts")
        with_email = await conn.fetchval("SELECT COUNT(*) FROM lead_contacts WHERE email IS NOT NULL")
        verified = await conn.fetchval("SELECT COUNT(*) FROM lead_contacts WHERE email_confidence >= 0.9")
        with_linkedin_c = await conn.fetchval("SELECT COUNT(*) FROM lead_contacts WHERE linkedin_url IS NOT NULL")

        logger.info("\nCONTACTS:")
        logger.info(f"  Total:           {total_contacts:,}")
        logger.info(f"  With email:      {with_email:,}")
        logger.info(f"  Verified (90%+): {verified:,}")
        logger.info(f"  With LinkedIn:   {with_linkedin_c:,}")

        # Intent breakdown
        hot = await conn.fetchval("SELECT COUNT(*) FROM lead_companies WHERE intent_level = 'hot'")
        warm = await conn.fetchval("SELECT COUNT(*) FROM lead_companies WHERE intent_level = 'warm'")
        lukewarm = await conn.fetchval("SELECT COUNT(*) FROM lead_companies WHERE intent_level = 'lukewarm'")

        logger.info("\nINTENT LEVELS:")
        logger.info(f"  HOT (80+):       {hot:,}")
        logger.info(f"  WARM (50-79):    {warm:,}")
        logger.info(f"  LUKEWARM (25-49):{lukewarm:,}")

        # Email sources
        sources = await conn.fetch('''
            SELECT email_source, COUNT(*) as count
            FROM lead_contacts
            WHERE email IS NOT NULL
            GROUP BY email_source
            ORDER BY count DESC
        ''')

        if sources:
            logger.info("\nEMAIL SOURCES:")
            for s in sources:
                logger.info(f"  {s['email_source'] or 'unknown':20s} {s['count']:,}")

        # Top companies by intent
        top = await conn.fetch('''
            SELECT name, intent_score, intent_level
            FROM lead_companies
            WHERE intent_score >= 25
            ORDER BY intent_score DESC
            LIMIT 5
        ''')

        if top:
            logger.info("\nTOP INTENT COMPANIES:")
            for c in top:
                logger.info(f"  {c['intent_score']:3d} [{c['intent_level']:8s}] {c['name'][:50]}")

        await conn.close()

    except Exception as e:
        logger.error(f"Database error: {e}")
        logger.info("\nMake sure DATABASE_URL is set correctly in .env")


async def run_init(config: Config) -> None:
    """Initialize or migrate database schema."""
    logger.info("=" * 60)
    logger.info("INITIALIZING DATABASE")
    logger.info("=" * 60)

    conn = await asyncpg.connect(config.database.url)

    # Check if tables exist
    tables = await conn.fetch('''
        SELECT table_name FROM information_schema.tables
        WHERE table_schema = 'public'
    ''')
    table_names = [t['table_name'] for t in tables]

    logger.info(f"Existing tables: {', '.join(table_names) or 'none'}")

    # Add intent columns if missing
    if 'lead_companies' in table_names:
        try:
            await conn.execute('''
                ALTER TABLE lead_companies
                ADD COLUMN IF NOT EXISTS intent_score INTEGER DEFAULT 0,
                ADD COLUMN IF NOT EXISTS intent_level TEXT DEFAULT 'cold',
                ADD COLUMN IF NOT EXISTS intent_signals JSONB DEFAULT '{}'
            ''')
            logger.info("Added intent columns to lead_companies")
        except Exception as e:
            logger.debug(f"Intent columns: {e}")

    # Add email columns if missing
    if 'lead_contacts' in table_names:
        try:
            await conn.execute('''
                ALTER TABLE lead_contacts
                ADD COLUMN IF NOT EXISTS email_confidence NUMERIC(3,2) DEFAULT 0,
                ADD COLUMN IF NOT EXISTS email_source TEXT DEFAULT 'unknown'
            ''')
            logger.info("Added email columns to lead_contacts")
        except Exception as e:
            logger.debug(f"Email columns: {e}")

    # Create indexes
    try:
        await conn.execute('''
            CREATE INDEX IF NOT EXISTS idx_contacts_email ON lead_contacts(email);
            CREATE INDEX IF NOT EXISTS idx_contacts_company ON lead_contacts(company_id);
            CREATE INDEX IF NOT EXISTS idx_companies_intent ON lead_companies(intent_score);
            CREATE INDEX IF NOT EXISTS idx_companies_domain ON lead_companies(domain);
        ''')
        logger.info("Created indexes")
    except Exception as e:
        logger.debug(f"Indexes: {e}")

    logger.info("Database initialization complete")

    await conn.close()
