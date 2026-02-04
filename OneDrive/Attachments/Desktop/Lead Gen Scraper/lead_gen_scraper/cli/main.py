"""
Lead Gen CLI - Unified command-line interface.

Usage:
    leadgen scrape --source linkedin --query "marketing agencies" --location "NYC"
    leadgen enrich --verify-emails --max 100
    leadgen intent --detect-all --min-score 25
    leadgen export --format csv --output leads.csv
"""
import asyncio
import click
import sys
import os

# Add parent to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from lead_gen_scraper.core.config import get_config
from lead_gen_scraper.core.logging import setup_logging, get_logger


@click.group()
@click.option('--debug', is_flag=True, help='Enable debug logging')
@click.option('--quiet', is_flag=True, help='Minimal output')
@click.pass_context
def cli(ctx, debug: bool, quiet: bool):
    """Lead Generation CLI - Find, enrich, and score leads."""
    ctx.ensure_object(dict)

    # Setup logging
    level = 'DEBUG' if debug else ('WARNING' if quiet else 'INFO')
    setup_logging(level=level)

    # Load config
    ctx.obj['config'] = get_config()
    ctx.obj['logger'] = get_logger('cli')


# =============================================================================
# SCRAPE Commands
# =============================================================================

@cli.group()
@click.pass_context
def scrape(ctx):
    """Scrape companies and contacts from various sources."""
    pass


@scrape.command('linkedin')
@click.option('--companies', '-n', default=10, help='Number of companies to scrape')
@click.option('--employees', '-e', default=10, help='Max employees per company')
@click.option('--verify-emails', is_flag=True, help='Verify emails via SMTP')
@click.pass_context
def scrape_linkedin(ctx, companies: int, employees: int, verify_emails: bool):
    """Scrape real employees from LinkedIn."""
    from lead_gen_scraper.cli.commands.scrape import run_linkedin_scrape

    asyncio.run(run_linkedin_scrape(
        max_companies=companies,
        max_employees=employees,
        verify_emails=verify_emails,
        config=ctx.obj['config'],
    ))


@scrape.command('websites')
@click.option('--companies', '-n', default=10, help='Number of companies to scrape')
@click.option('--pages', default=['team', 'about', 'contact'], multiple=True, help='Pages to scrape')
@click.pass_context
def scrape_websites(ctx, companies: int, pages: tuple):
    """Scrape contact info from company websites."""
    from lead_gen_scraper.cli.commands.scrape import run_website_scrape

    asyncio.run(run_website_scrape(
        max_companies=companies,
        pages=list(pages),
        config=ctx.obj['config'],
    ))


# =============================================================================
# ENRICH Commands
# =============================================================================

@cli.group()
@click.pass_context
def enrich(ctx):
    """Enrich leads with email, phone, and other data."""
    pass


@enrich.command('emails')
@click.option('--max', '-n', 'max_contacts', default=100, help='Max contacts to enrich')
@click.option('--verify/--no-verify', default=True, help='Verify via SMTP')
@click.option('--pattern-only', is_flag=True, help='Only use pattern generation')
@click.pass_context
def enrich_emails(ctx, max_contacts: int, verify: bool, pattern_only: bool):
    """Find and verify email addresses for contacts."""
    from lead_gen_scraper.cli.commands.enrich import run_email_enrichment

    asyncio.run(run_email_enrichment(
        max_contacts=max_contacts,
        verify=verify,
        pattern_only=pattern_only,
        config=ctx.obj['config'],
    ))


# =============================================================================
# INTENT Commands
# =============================================================================

@cli.group()
@click.pass_context
def intent(ctx):
    """Detect intent signals (hiring, funding, tech stack)."""
    pass


@intent.command('detect')
@click.option('--companies', '-n', default=20, help='Number of companies to analyze')
@click.option('--min-score', default=25, help='Minimum intent score to save')
@click.option('--hiring/--no-hiring', default=True, help='Detect hiring signals')
@click.option('--news/--no-news', default=True, help='Detect news/funding signals')
@click.option('--tech/--no-tech', default=True, help='Detect tech stack')
@click.pass_context
def intent_detect(ctx, companies: int, min_score: int, hiring: bool, news: bool, tech: bool):
    """Detect intent signals for companies."""
    from lead_gen_scraper.cli.commands.intent import run_intent_detection

    asyncio.run(run_intent_detection(
        max_companies=companies,
        min_score=min_score,
        enable_hiring=hiring,
        enable_news=news,
        enable_tech=tech,
        config=ctx.obj['config'],
    ))


@intent.command('hiring')
@click.option('--companies', '-n', default=20, help='Number of companies to check')
@click.pass_context
def intent_hiring(ctx, companies: int):
    """Find companies that are actively hiring."""
    from lead_gen_scraper.cli.commands.intent import run_hiring_detection

    asyncio.run(run_hiring_detection(
        max_companies=companies,
        config=ctx.obj['config'],
    ))


# =============================================================================
# EXPORT Commands
# =============================================================================

@cli.group()
@click.pass_context
def export(ctx):
    """Export leads to various formats."""
    pass


@export.command('csv')
@click.option('--output', '-o', default='leads.csv', help='Output file path')
@click.option('--verified-only', is_flag=True, help='Only export verified contacts')
@click.option('--min-score', default=0, help='Minimum lead score')
@click.pass_context
def export_csv(ctx, output: str, verified_only: bool, min_score: int):
    """Export leads to CSV file."""
    from lead_gen_scraper.cli.commands.export import run_csv_export

    asyncio.run(run_csv_export(
        output_path=output,
        verified_only=verified_only,
        min_score=min_score,
        config=ctx.obj['config'],
    ))


# =============================================================================
# STATUS Commands
# =============================================================================

@cli.command('status')
@click.pass_context
def status(ctx):
    """Show database status and statistics."""
    from lead_gen_scraper.cli.commands.status import run_status

    asyncio.run(run_status(config=ctx.obj['config']))


@cli.command('init')
@click.pass_context
def init_db(ctx):
    """Initialize or migrate database schema."""
    from lead_gen_scraper.cli.commands.status import run_init

    asyncio.run(run_init(config=ctx.obj['config']))


def main():
    """Entry point."""
    cli(obj={})


if __name__ == '__main__':
    main()
