"""
Intent Detection Commands.
"""
import asyncio
import asyncpg
import json
import csv
from typing import Optional

from lead_gen_scraper.core.config import Config
from lead_gen_scraper.core.logging import get_logger, ProgressLogger
from lead_gen_scraper.intent import IntentDetector, IntentLevel

logger = get_logger(__name__)


async def run_intent_detection(
    max_companies: int,
    min_score: int,
    enable_hiring: bool,
    enable_news: bool,
    enable_tech: bool,
    config: Config,
) -> None:
    """Run intent detection on companies in database."""
    logger.info("=" * 60)
    logger.info("INTENT SIGNAL DETECTION")
    logger.info("=" * 60)

    conn = await asyncpg.connect(config.database.url)

    # Get companies
    companies = await conn.fetch('''
        SELECT id, name, domain
        FROM lead_companies
        WHERE domain IS NOT NULL
        ORDER BY RANDOM()
        LIMIT $1
    ''', max_companies)

    logger.info(f"Analyzing {len(companies)} companies...")

    detector = IntentDetector(
        enable_hiring=enable_hiring,
        enable_news=enable_news,
        enable_tech=enable_tech,
    )

    results = []
    progress = ProgressLogger(__name__, len(companies))

    for company in companies:
        try:
            intent = await detector.detect(
                company_name=company['name'],
                company_domain=company['domain'],
            )

            level_icon = {
                IntentLevel.HOT: "HOT",
                IntentLevel.WARM: "WARM",
                IntentLevel.LUKEWARM: "OK",
                IntentLevel.COLD: "--",
            }

            msg = f"{company['name'][:40]} - Score: {intent.intent_score} [{level_icon[intent.intent_level]}]"

            if intent.primary_opportunity:
                msg += f" - {intent.primary_opportunity}"

            progress.update(msg)

            if intent.intent_score >= min_score:
                results.append({
                    'company_id': company['id'],
                    'company': company['name'],
                    'domain': company['domain'],
                    'intent_score': intent.intent_score,
                    'intent_level': intent.intent_level.value,
                    'primary_opportunity': intent.primary_opportunity or '',
                    'hiring_jobs': intent.hiring_signal.total_jobs if intent.hiring_signal else 0,
                    'has_funding': bool(intent.news_signal and intent.news_signal.funding_rounds),
                    'tech_count': len(intent.tech_signal.technologies) if intent.tech_signal else 0,
                    'signals': [s.signal_type for s in intent.signals],
                })

                # Update database
                signals_json = json.dumps({
                    'signals': [s.signal_type for s in intent.signals],
                    'opportunity': intent.primary_opportunity,
                    'hiring_jobs': intent.hiring_signal.total_jobs if intent.hiring_signal else 0,
                })

                await conn.execute('''
                    UPDATE lead_companies
                    SET intent_score = $1, intent_level = $2, intent_signals = $3::jsonb, updated_at = NOW()
                    WHERE id = $4
                ''', intent.intent_score, intent.intent_level.value, signals_json, company['id'])

        except Exception as e:
            logger.error(f"Error processing {company['name']}: {e}")

    progress.complete("Intent detection complete")

    # Summary
    hot_count = len([r for r in results if r['intent_level'] == 'hot'])
    warm_count = len([r for r in results if r['intent_level'] == 'warm'])

    logger.info("=" * 60)
    logger.info(f"Companies analyzed: {len(companies)}")
    logger.info(f"With intent signals: {len(results)}")
    logger.info(f"  HOT (80+): {hot_count}")
    logger.info(f"  WARM (50-79): {warm_count}")

    # Export
    if results:
        results.sort(key=lambda x: x['intent_score'], reverse=True)

        with open('high_intent_companies.csv', 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'company', 'domain', 'intent_score', 'intent_level',
                'primary_opportunity', 'hiring_jobs', 'has_funding', 'tech_count'
            ])
            writer.writeheader()
            for r in results:
                del r['company_id']
                del r['signals']
                writer.writerow(r)

        logger.info(f"Exported to: high_intent_companies.csv")

    await conn.close()


async def run_hiring_detection(
    max_companies: int,
    config: Config,
) -> None:
    """Find companies that are actively hiring."""
    logger.info("=" * 60)
    logger.info("HIRING SIGNAL DETECTION")
    logger.info("=" * 60)

    conn = await asyncpg.connect(config.database.url)

    companies = await conn.fetch('''
        SELECT id, name, domain
        FROM lead_companies
        WHERE domain IS NOT NULL
        ORDER BY RANDOM()
        LIMIT $1
    ''', max_companies)

    logger.info(f"Checking {len(companies)} companies for hiring signals...")

    from lead_gen_scraper.intent import JobBoardScraper

    scraper = JobBoardScraper()
    results = []

    progress = ProgressLogger(__name__, len(companies))

    for company in companies:
        try:
            signal = await scraper.get_hiring_signal(
                company_name=company['name'],
                company_domain=company['domain'],
            )

            if signal.total_jobs > 0:
                msg = f"{company['name'][:40]} - {signal.total_jobs} jobs ({signal.hiring_velocity})"
                progress.update(msg)

                results.append({
                    'company': company['name'],
                    'domain': company['domain'],
                    'jobs': signal.total_jobs,
                    'velocity': signal.hiring_velocity,
                    'departments': signal.departments_hiring,
                    'signal_strength': signal.signal_strength,
                })
            else:
                progress.update(f"{company['name'][:40]} - No jobs found")

        except Exception as e:
            logger.error(f"Error: {e}")

    progress.complete("Hiring detection complete")

    # Summary
    logger.info(f"Companies hiring: {len(results)}")

    if results:
        results.sort(key=lambda x: x['signal_strength'], reverse=True)

        for r in results[:10]:
            logger.info(f"  {r['jobs']:3d} jobs - {r['company'][:40]} ({r['velocity']})")

    await conn.close()
