#!/usr/bin/env python3
"""
Lead Gen Scraper - CLI Runner
Quick commands for running the lead finder
"""
import asyncio
import argparse
import sys
from pathlib import Path

# Add project to path
sys.path.insert(0, str(Path(__file__).parent))


async def run_migrations():
    """Run database migrations"""
    from lead_gen_scraper.lib.db import db

    print("Running migrations...")
    await db.connect()
    await db.run_migrations("sql/migrations")
    await db.close()
    print("Migrations complete!")


async def load_niches():
    """Load niche configurations from YAML files"""
    import json
    import yaml
    from lead_gen_scraper.lib.db import db

    print("Loading niches from YAML...")
    await db.connect()

    niches_dir = Path(__file__).parent / "lead_gen_scraper" / "niches"
    loaded = []

    for yaml_file in niches_dir.glob("*.yaml"):
        try:
            with open(yaml_file) as f:
                config = yaml.safe_load(f)

            # Convert lists/dicts to JSON strings for JSONB columns
            search_keywords = json.dumps(config.get("search", {}).get("keywords", []))
            excluded_keywords = json.dumps(config.get("search", {}).get("excluded_keywords", []))
            business_types = json.dumps(config.get("search", {}).get("business_types", []))
            target_roles = json.dumps(config.get("target_roles", {}))
            locations = json.dumps(config.get("search", {}).get("locations", []))
            sources_config = json.dumps(config.get("sources", {}))
            enrichment_config = json.dumps(config.get("enrichment", {}))
            scoring_weights = json.dumps(config.get("scoring", {}))

            await db.execute(
                """
                INSERT INTO lead_niches (
                    slug, name, description, search_keywords, excluded_keywords,
                    business_types, target_roles, locations,
                    sources_config, enrichment_config, scoring_weights
                ) VALUES ($1, $2, $3, $4::jsonb, $5::jsonb, $6::jsonb, $7::jsonb, $8::jsonb, $9::jsonb, $10::jsonb, $11::jsonb)
                ON CONFLICT (slug) DO UPDATE SET
                    name = EXCLUDED.name,
                    description = EXCLUDED.description,
                    search_keywords = EXCLUDED.search_keywords,
                    excluded_keywords = EXCLUDED.excluded_keywords,
                    business_types = EXCLUDED.business_types,
                    target_roles = EXCLUDED.target_roles,
                    locations = EXCLUDED.locations,
                    sources_config = EXCLUDED.sources_config,
                    enrichment_config = EXCLUDED.enrichment_config,
                    scoring_weights = EXCLUDED.scoring_weights
                """,
                config.get("slug"),
                config.get("name"),
                config.get("description"),
                search_keywords,
                excluded_keywords,
                business_types,
                target_roles,
                locations,
                sources_config,
                enrichment_config,
                scoring_weights,
            )
            loaded.append(config.get("slug"))
            print(f"  Loaded: {config.get('name')}")

        except Exception as e:
            print(f"  Error loading {yaml_file.name}: {e}")

    await db.close()
    print(f"Loaded {len(loaded)} niches!")


async def enrich_contact(first_name: str, last_name: str, domain: str, company_name: str = None):
    """Enrich a single contact to find their email"""
    from lead_gen_scraper.enrichment.waterfall import (
        WaterfallEnrichmentEngine,
        EnrichmentInput,
    )

    print(f"Enriching: {first_name} {last_name} @ {domain}")

    engine = WaterfallEnrichmentEngine(min_confidence=0.6)

    input_data = EnrichmentInput(
        first_name=first_name,
        last_name=last_name,
        company_domain=domain,
        company_name=company_name,
        website_url=f"https://{domain}",
    )

    result = await engine.enrich(input_data)

    if result.email:
        print(f"\n{'='*50}")
        print(f"EMAIL FOUND: {result.email}")
        print(f"Confidence:  {result.confidence:.0%}")
        print(f"Verified:    {'Yes' if result.verified else 'No'}")
        print(f"Source:      {result.source}")
        print(f"Provider:    {result.provider}")
        print(f"Latency:     {result.latency_ms}ms")
        print(f"{'='*50}")

        if result.all_candidates:
            print("\nAll candidates tried:")
            for c in result.all_candidates:
                mark = "[OK]" if c.get('verified') else "[??]"
                print(f"  {mark} {c.get('email', 'N/A')} ({c.get('confidence', 0):.0%})")
    else:
        print(f"\nNo email found. Error: {result.error}")
        if result.all_candidates:
            print("\nCandidates generated (unverified):")
            for c in result.all_candidates[:5]:
                print(f"  - {c.get('email', 'N/A')} (pattern: {c.get('pattern', 'unknown')})")

    return result


async def collect(niche: str, query: str, location: str = None, max_results: int = 50):
    """Run a collection"""
    from lead_gen_scraper.lib.db import db
    from lead_gen_scraper.collectors import GoogleMapsCollector
    from lead_gen_scraper.db.inserter import LeadDatabaseInserter

    print(f"Collecting leads for: {query}")
    if location:
        print(f"Location: {location}")

    await db.connect()

    # Get niche ID
    niche_row = await db.fetchrow(
        "SELECT id FROM lead_niches WHERE slug = $1", niche
    )
    niche_id = str(niche_row["id"]) if niche_row else None

    # Initialize collector and inserter
    collector = GoogleMapsCollector()
    inserter = LeadDatabaseInserter(db)
    await inserter.initialize()

    # Run collection
    result = await collector.collect(
        query=query,
        location=location,
        max_results=max_results,
    )

    print(f"Found {len(result.companies)} companies")

    # Insert results
    new_count = 0
    for company in result.companies:
        is_new, _ = await inserter.insert_company(
            company.to_dict(),
            niche_id=niche_id,
        )
        if is_new:
            new_count += 1

    await db.close()
    print(f"Inserted {new_count} new companies ({len(result.companies) - new_count} duplicates)")


def run_server():
    """Run the FastAPI server"""
    import uvicorn
    from lead_gen_scraper.lib.settings import settings

    print(f"Starting server on {settings.api_host}:{settings.api_port}")
    uvicorn.run(
        "lead_gen_scraper.api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug,
    )


def main():
    parser = argparse.ArgumentParser(description="Lead Gen Scraper CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # Migrate command
    subparsers.add_parser("migrate", help="Run database migrations")

    # Load niches command
    subparsers.add_parser("load-niches", help="Load niches from YAML files")

    # Collect command
    collect_parser = subparsers.add_parser("collect", help="Run a collection")
    collect_parser.add_argument("--niche", "-n", default="local_services", help="Niche slug")
    collect_parser.add_argument("--query", "-q", required=True, help="Search query")
    collect_parser.add_argument("--location", "-l", help="Location filter")
    collect_parser.add_argument("--max", "-m", type=int, default=50, help="Max results")

    # Server command
    subparsers.add_parser("server", help="Run the API server")

    # Enrich command
    enrich_parser = subparsers.add_parser("enrich", help="Find email for a contact")
    enrich_parser.add_argument("--first", "-f", required=True, help="First name")
    enrich_parser.add_argument("--last", "-l", required=True, help="Last name")
    enrich_parser.add_argument("--domain", "-d", required=True, help="Company domain (e.g. acme.com)")
    enrich_parser.add_argument("--company", "-c", help="Company name (optional)")

    args = parser.parse_args()

    if args.command == "migrate":
        asyncio.run(run_migrations())
    elif args.command == "load-niches":
        asyncio.run(load_niches())
    elif args.command == "collect":
        asyncio.run(collect(args.niche, args.query, args.location, args.max))
    elif args.command == "server":
        run_server()
    elif args.command == "enrich":
        asyncio.run(enrich_contact(args.first, args.last, args.domain, args.company))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
