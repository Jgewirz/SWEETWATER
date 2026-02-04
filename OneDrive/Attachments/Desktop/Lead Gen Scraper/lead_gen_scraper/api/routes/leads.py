"""
Leads API endpoints - CRUD for companies and contacts
"""
from typing import Optional, List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ...lib.db import get_db, DatabasePool

router = APIRouter()


class CompanyResponse(BaseModel):
    """Company response model"""
    id: str
    name: str
    domain: Optional[str] = None
    website: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    industry: Optional[str] = None
    google_rating: Optional[float] = None
    google_review_count: Optional[int] = None
    quality_score: int
    status: str
    created_at: str


class ContactResponse(BaseModel):
    """Contact response model"""
    id: str
    company_id: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    job_title: Optional[str] = None
    seniority_level: Optional[str] = None
    is_decision_maker: bool
    quality_score: int
    status: str


class LeadsStats(BaseModel):
    """Leads statistics"""
    total_companies: int
    total_contacts: int
    avg_company_score: float
    avg_contact_score: float
    verified_emails: int
    decision_makers: int


@router.get("/companies")
async def list_companies(
    niche_id: Optional[str] = None,
    min_score: int = Query(0, ge=0, le=100),
    city: Optional[str] = None,
    state: Optional[str] = None,
    has_email: Optional[bool] = None,
    has_phone: Optional[bool] = None,
    status: Optional[str] = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: DatabasePool = Depends(get_db),
):
    """List companies with filtering"""
    query = """
        SELECT
            id, name, domain, website, phone, email,
            address, city, state, industry,
            google_rating, google_review_count,
            quality_score, status, created_at
        FROM lead_companies
        WHERE quality_score >= $1
    """
    params = [min_score]
    param_num = 2

    if niche_id:
        query += f" AND niche_id = ${param_num}"
        params.append(niche_id)
        param_num += 1

    if city:
        query += f" AND LOWER(city) = LOWER(${param_num})"
        params.append(city)
        param_num += 1

    if state:
        query += f" AND LOWER(state) = LOWER(${param_num})"
        params.append(state)
        param_num += 1

    if has_email is True:
        query += " AND email IS NOT NULL"
    elif has_email is False:
        query += " AND email IS NULL"

    if has_phone is True:
        query += " AND phone IS NOT NULL"
    elif has_phone is False:
        query += " AND phone IS NULL"

    if status:
        query += f" AND status = ${param_num}"
        params.append(status)
        param_num += 1

    query += f" ORDER BY quality_score DESC, created_at DESC LIMIT ${param_num} OFFSET ${param_num + 1}"
    params.extend([limit, offset])

    rows = await db.fetch(query, *params)

    return {
        "companies": [
            {
                "id": str(row["id"]),
                "name": row["name"],
                "domain": row["domain"],
                "website": row["website"],
                "phone": row["phone"],
                "email": row["email"],
                "address": row["address"],
                "city": row["city"],
                "state": row["state"],
                "industry": row["industry"],
                "google_rating": float(row["google_rating"]) if row["google_rating"] else None,
                "google_review_count": row["google_review_count"],
                "quality_score": row["quality_score"],
                "status": row["status"],
                "created_at": row["created_at"].isoformat(),
            }
            for row in rows
        ],
        "count": len(rows),
        "limit": limit,
        "offset": offset,
    }


@router.get("/companies/{company_id}")
async def get_company(
    company_id: str,
    db: DatabasePool = Depends(get_db),
):
    """Get company details with contacts"""
    # Get company
    company = await db.fetchrow(
        """
        SELECT * FROM lead_companies WHERE id = $1
        """,
        company_id,
    )

    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    # Get contacts
    contacts = await db.fetch(
        """
        SELECT * FROM lead_contacts WHERE company_id = $1
        ORDER BY quality_score DESC
        """,
        company_id,
    )

    return {
        "company": dict(company),
        "contacts": [dict(c) for c in contacts],
    }


@router.get("/contacts")
async def list_contacts(
    company_id: Optional[str] = None,
    seniority: Optional[str] = None,
    has_email: Optional[bool] = None,
    is_decision_maker: Optional[bool] = None,
    min_score: int = Query(0, ge=0, le=100),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: DatabasePool = Depends(get_db),
):
    """List contacts with filtering"""
    query = """
        SELECT
            id, company_id, first_name, last_name, full_name,
            email, phone, job_title, seniority_level,
            is_decision_maker, quality_score, status
        FROM lead_contacts
        WHERE quality_score >= $1
    """
    params = [min_score]
    param_num = 2

    if company_id:
        query += f" AND company_id = ${param_num}"
        params.append(company_id)
        param_num += 1

    if seniority:
        query += f" AND seniority_level = ${param_num}"
        params.append(seniority)
        param_num += 1

    if has_email is True:
        query += " AND email IS NOT NULL"
    elif has_email is False:
        query += " AND email IS NULL"

    if is_decision_maker is True:
        query += " AND is_decision_maker = true"
    elif is_decision_maker is False:
        query += " AND is_decision_maker = false"

    query += f" ORDER BY quality_score DESC LIMIT ${param_num} OFFSET ${param_num + 1}"
    params.extend([limit, offset])

    rows = await db.fetch(query, *params)

    return {
        "contacts": [
            {
                "id": str(row["id"]),
                "company_id": str(row["company_id"]) if row["company_id"] else None,
                "first_name": row["first_name"],
                "last_name": row["last_name"],
                "full_name": row["full_name"],
                "email": row["email"],
                "phone": row["phone"],
                "job_title": row["job_title"],
                "seniority_level": row["seniority_level"],
                "is_decision_maker": row["is_decision_maker"],
                "quality_score": row["quality_score"],
                "status": row["status"],
            }
            for row in rows
        ],
        "count": len(rows),
        "limit": limit,
        "offset": offset,
    }


@router.get("/stats")
async def get_stats(
    niche_id: Optional[str] = None,
    db: DatabasePool = Depends(get_db),
):
    """Get lead statistics"""
    if niche_id:
        stats = await db.fetchrow(
            """
            SELECT
                COUNT(DISTINCT lc.id) as total_companies,
                COUNT(DISTINCT lct.id) as total_contacts,
                COALESCE(AVG(lc.quality_score), 0) as avg_company_score,
                COALESCE(AVG(lct.quality_score), 0) as avg_contact_score,
                COUNT(DISTINCT lct.id) FILTER (WHERE lct.email_status = 'valid') as verified_emails,
                COUNT(DISTINCT lct.id) FILTER (WHERE lct.is_decision_maker = true) as decision_makers
            FROM lead_companies lc
            LEFT JOIN lead_contacts lct ON lct.company_id = lc.id
            WHERE lc.niche_id = $1
            """,
            niche_id,
        )
    else:
        stats = await db.fetchrow(
            """
            SELECT
                COUNT(DISTINCT lc.id) as total_companies,
                COUNT(DISTINCT lct.id) as total_contacts,
                COALESCE(AVG(lc.quality_score), 0) as avg_company_score,
                COALESCE(AVG(lct.quality_score), 0) as avg_contact_score,
                COUNT(DISTINCT lct.id) FILTER (WHERE lct.email_status = 'valid') as verified_emails,
                COUNT(DISTINCT lct.id) FILTER (WHERE lct.is_decision_maker = true) as decision_makers
            FROM lead_companies lc
            LEFT JOIN lead_contacts lct ON lct.company_id = lc.id
            """
        )

    return {
        "total_companies": stats["total_companies"],
        "total_contacts": stats["total_contacts"],
        "avg_company_score": round(float(stats["avg_company_score"]), 1),
        "avg_contact_score": round(float(stats["avg_contact_score"]), 1),
        "verified_emails": stats["verified_emails"],
        "decision_makers": stats["decision_makers"],
    }
