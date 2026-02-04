"""
Collections API endpoints - Trigger and monitor lead collection runs
"""
from typing import Optional, List
from datetime import datetime
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel

from ...lib.db import get_db, DatabasePool
from ...lib.settings import settings
from ...collectors import GoogleMapsCollector, YelpCollector, WebsiteContactScraper
from ...db.inserter import LeadDatabaseInserter

router = APIRouter()


class CollectionRequest(BaseModel):
    """Request to start a collection run"""
    niche_id: Optional[str] = None
    queries: List[str]
    location: Optional[str] = None
    sources: List[str] = ["google_maps"]
    max_results_per_query: int = 50


class CollectionStatus(BaseModel):
    """Collection run status"""
    id: str
    status: str
    companies_found: int
    contacts_found: int
    companies_new: int
    duplicates_skipped: int
    errors: int
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


# Store for active runs (in production, use Redis)
active_runs = {}


async def run_collection(
    run_id: str,
    request: CollectionRequest,
    db: DatabasePool,
):
    """Background task to run collection"""
    inserter = LeadDatabaseInserter(db)
    await inserter.initialize()

    # Update run status to running
    await db.execute(
        """
        UPDATE lead_collection_runs
        SET status = 'running', started_at = NOW()
        WHERE id = $1
        """,
        run_id,
    )

    total_companies = 0
    total_contacts = 0
    new_companies = 0
    duplicates = 0
    errors = 0
    error_log = []

    # Get source IDs
    source_ids = {}
    for source in request.sources:
        row = await db.fetchrow(
            "SELECT id FROM lead_sources WHERE slug = $1",
            source,
        )
        if row:
            source_ids[source] = str(row["id"])

    for source in request.sources:
        try:
            # Initialize collector
            collector = None
            if source == "google_maps":
                collector = GoogleMapsCollector()
            elif source == "yelp":
                collector = YelpCollector()
            elif source == "website_scraper":
                collector = WebsiteContactScraper()
            else:
                continue

            # Run queries
            for query in request.queries:
                try:
                    result = await collector.collect(
                        query=query,
                        location=request.location,
                        max_results=request.max_results_per_query,
                    )

                    # Insert companies
                    for company in result.companies:
                        is_new, company_id = await inserter.insert_company(
                            company.to_dict(),
                            niche_id=request.niche_id,
                            source_id=source_ids.get(source),
                            collection_run_id=run_id,
                        )

                        total_companies += 1
                        if is_new:
                            new_companies += 1
                        else:
                            duplicates += 1

                        # Insert contacts
                        for contact in company.contacts:
                            await inserter.insert_contact(
                                contact.to_dict(),
                                company_id=company_id,
                                source_id=source_ids.get(source),
                                collection_run_id=run_id,
                            )
                            total_contacts += 1

                    errors += len(result.errors)
                    error_log.extend(result.errors)

                except Exception as e:
                    errors += 1
                    error_log.append(f"Query '{query}' failed: {str(e)}")

        except Exception as e:
            errors += 1
            error_log.append(f"Source '{source}' failed: {str(e)}")

    # Update run with final stats
    await db.execute(
        """
        UPDATE lead_collection_runs SET
            status = 'completed',
            companies_found = $2,
            contacts_found = $3,
            companies_new = $4,
            duplicates_skipped = $5,
            errors = $6,
            error_log = $7,
            completed_at = NOW(),
            duration_seconds = EXTRACT(EPOCH FROM (NOW() - started_at))::INTEGER
        WHERE id = $1
        """,
        run_id,
        total_companies,
        total_contacts,
        new_companies,
        duplicates,
        errors,
        error_log,
    )


@router.post("/start")
async def start_collection(
    request: CollectionRequest,
    background_tasks: BackgroundTasks,
    db: DatabasePool = Depends(get_db),
):
    """Start a new collection run"""
    # Create run record
    run_id = str(uuid4())

    await db.execute(
        """
        INSERT INTO lead_collection_runs (
            id, niche_id, status, triggered_by, search_config
        ) VALUES ($1, $2, 'pending', 'api', $3)
        """,
        run_id,
        request.niche_id,
        {
            "queries": request.queries,
            "location": request.location,
            "sources": request.sources,
            "max_results_per_query": request.max_results_per_query,
        },
    )

    # Start background task
    background_tasks.add_task(run_collection, run_id, request, db)

    return {
        "run_id": run_id,
        "status": "pending",
        "message": "Collection started",
    }


@router.get("/{run_id}")
async def get_collection_status(
    run_id: str,
    db: DatabasePool = Depends(get_db),
):
    """Get collection run status"""
    row = await db.fetchrow(
        """
        SELECT
            id, status, companies_found, contacts_found,
            companies_new, duplicates_skipped, errors,
            started_at, completed_at, duration_seconds,
            error_log
        FROM lead_collection_runs
        WHERE id = $1
        """,
        run_id,
    )

    if not row:
        raise HTTPException(status_code=404, detail="Collection run not found")

    return {
        "id": str(row["id"]),
        "status": row["status"],
        "companies_found": row["companies_found"],
        "contacts_found": row["contacts_found"],
        "companies_new": row["companies_new"],
        "duplicates_skipped": row["duplicates_skipped"],
        "errors": row["errors"],
        "started_at": row["started_at"].isoformat() if row["started_at"] else None,
        "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None,
        "duration_seconds": row["duration_seconds"],
        "error_log": row["error_log"],
    }


@router.get("")
async def list_collections(
    niche_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 20,
    db: DatabasePool = Depends(get_db),
):
    """List collection runs"""
    query = """
        SELECT
            id, niche_id, status, companies_found, contacts_found,
            companies_new, duplicates_skipped, errors,
            started_at, completed_at, duration_seconds
        FROM lead_collection_runs
        WHERE 1=1
    """
    params = []
    param_num = 1

    if niche_id:
        query += f" AND niche_id = ${param_num}"
        params.append(niche_id)
        param_num += 1

    if status:
        query += f" AND status = ${param_num}"
        params.append(status)
        param_num += 1

    query += f" ORDER BY created_at DESC LIMIT ${param_num}"
    params.append(limit)

    rows = await db.fetch(query, *params)

    return {
        "runs": [
            {
                "id": str(row["id"]),
                "niche_id": str(row["niche_id"]) if row["niche_id"] else None,
                "status": row["status"],
                "companies_found": row["companies_found"],
                "contacts_found": row["contacts_found"],
                "companies_new": row["companies_new"],
                "duplicates_skipped": row["duplicates_skipped"],
                "errors": row["errors"],
                "started_at": row["started_at"].isoformat() if row["started_at"] else None,
                "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None,
                "duration_seconds": row["duration_seconds"],
            }
            for row in rows
        ],
    }


@router.post("/{run_id}/cancel")
async def cancel_collection(
    run_id: str,
    db: DatabasePool = Depends(get_db),
):
    """Cancel a running collection"""
    result = await db.execute(
        """
        UPDATE lead_collection_runs
        SET status = 'cancelled', completed_at = NOW()
        WHERE id = $1 AND status IN ('pending', 'running')
        """,
        run_id,
    )

    return {"status": "cancelled", "run_id": run_id}
