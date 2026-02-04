"""
Enrichment API Routes - Email finding and verification endpoints
"""
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field, EmailStr
import asyncio

from ...lib.db import get_db, DatabasePool
from ...enrichment import (
    WaterfallEnrichmentEngine,
    EnrichmentInput,
    EmailVerifier,
    PatternGenerator,
    generate_email_permutations,
    validate_syntax,
)

router = APIRouter(prefix="/api/enrichment", tags=["enrichment"])


# Request/Response Models

class EmailFindRequest(BaseModel):
    """Request to find email for a person."""
    first_name: str = Field(..., min_length=1, description="Person's first name")
    last_name: str = Field(..., min_length=1, description="Person's last name")
    company_domain: str = Field(..., description="Company email domain")
    company_name: Optional[str] = Field(None, description="Company name")
    linkedin_url: Optional[str] = Field(None, description="Person's LinkedIn URL")
    company_linkedin_url: Optional[str] = Field(None, description="Company LinkedIn URL")
    website_url: Optional[str] = Field(None, description="Company website URL")


class EmailFindResponse(BaseModel):
    """Response with found email."""
    email: Optional[str]
    confidence: float
    verified: bool
    source: str
    provider: str
    latency_ms: int
    credits_used: float
    candidates: List[dict] = []


class EmailVerifyRequest(BaseModel):
    """Request to verify an email."""
    email: EmailStr


class EmailVerifyResponse(BaseModel):
    """Email verification result."""
    email: str
    is_valid: bool
    syntax_valid: bool
    mx_valid: bool
    smtp_valid: Optional[bool]
    is_catchall: Optional[bool]
    is_disposable: bool
    is_role_based: bool
    confidence: float
    mx_records: List[str]
    verification_method: str
    error: Optional[str]


class EmailPatternRequest(BaseModel):
    """Request to generate email patterns."""
    first_name: str
    last_name: str
    domain: str
    max_permutations: int = Field(default=10, le=20)


class BulkEnrichRequest(BaseModel):
    """Request for bulk enrichment."""
    contacts: List[EmailFindRequest]
    concurrency: int = Field(default=3, le=10)


class CompanyEnrichRequest(BaseModel):
    """Request to enrich all contacts for a company."""
    company_id: str
    max_contacts: int = Field(default=20, le=100)
    title_filters: Optional[List[str]] = Field(
        default=None,
        description="Filter by job titles (e.g., ['CEO', 'Founder', 'Director'])"
    )


# Endpoints

@router.post("/find-email", response_model=EmailFindResponse)
async def find_email(
    request: EmailFindRequest,
    db: DatabasePool = Depends(get_db),
):
    """
    Find email address for a person using waterfall enrichment.

    Tries multiple providers in sequence until a verified email is found:
    1. Pattern generation (free)
    2. Website scraping
    3. LinkedIn scraping
    4. Hunter.io API
    """
    engine = WaterfallEnrichmentEngine(db=db)

    input_data = EnrichmentInput(
        first_name=request.first_name,
        last_name=request.last_name,
        company_domain=request.company_domain,
        company_name=request.company_name,
        linkedin_url=request.linkedin_url,
        company_linkedin_url=request.company_linkedin_url,
        website_url=request.website_url,
    )

    result = await engine.enrich(input_data)

    return EmailFindResponse(
        email=result.email,
        confidence=result.confidence,
        verified=result.verified,
        source=result.source,
        provider=result.provider,
        latency_ms=result.latency_ms,
        credits_used=result.credits_used,
        candidates=result.all_candidates,
    )


@router.post("/verify-email", response_model=EmailVerifyResponse)
async def verify_email(request: EmailVerifyRequest):
    """
    Verify an email address.

    Performs multiple checks:
    - Syntax validation
    - MX record lookup
    - SMTP verification
    - Catch-all detection
    - Disposable email detection
    """
    verifier = EmailVerifier(smtp_enabled=True, catchall_check=True)
    result = await verifier.verify(request.email)

    return EmailVerifyResponse(
        email=result.email,
        is_valid=result.is_valid,
        syntax_valid=result.syntax_valid,
        mx_valid=result.mx_valid,
        smtp_valid=result.smtp_valid,
        is_catchall=result.is_catchall,
        is_disposable=result.is_disposable,
        is_role_based=result.is_role_based,
        confidence=result.confidence,
        mx_records=result.mx_records,
        verification_method=result.verification_method,
        error=result.error,
    )


@router.post("/generate-patterns")
async def generate_patterns(request: EmailPatternRequest):
    """
    Generate possible email permutations for a person.

    Returns common email formats like:
    - firstname.lastname@domain.com
    - flastname@domain.com
    - firstname@domain.com
    """
    permutations = generate_email_permutations(
        first_name=request.first_name,
        last_name=request.last_name,
        domain=request.domain,
        max_permutations=request.max_permutations,
    )

    return {
        "permutations": permutations,
        "count": len(permutations),
    }


@router.post("/bulk-enrich")
async def bulk_enrich(
    request: BulkEnrichRequest,
    background_tasks: BackgroundTasks,
    db: DatabasePool = Depends(get_db),
):
    """
    Enrich multiple contacts in parallel.

    Returns immediately with a task ID for tracking.
    Results are stored in the database.
    """
    if len(request.contacts) > 50:
        raise HTTPException(
            status_code=400,
            detail="Maximum 50 contacts per bulk request"
        )

    engine = WaterfallEnrichmentEngine(db=db)

    inputs = [
        EnrichmentInput(
            first_name=c.first_name,
            last_name=c.last_name,
            company_domain=c.company_domain,
            company_name=c.company_name,
            linkedin_url=c.linkedin_url,
            company_linkedin_url=c.company_linkedin_url,
            website_url=c.website_url,
        )
        for c in request.contacts
    ]

    # Run enrichment
    results = await engine.enrich_batch(inputs, concurrency=request.concurrency)

    return {
        "total": len(results),
        "successful": sum(1 for r in results if r.email),
        "results": [
            {
                "first_name": inputs[i].first_name,
                "last_name": inputs[i].last_name,
                "domain": inputs[i].company_domain,
                "email": r.email,
                "confidence": r.confidence,
                "verified": r.verified,
                "provider": r.provider,
            }
            for i, r in enumerate(results)
        ],
    }


@router.post("/enrich-company")
async def enrich_company_contacts(
    request: CompanyEnrichRequest,
    db: DatabasePool = Depends(get_db),
):
    """
    Find and enrich employee emails for a company.

    1. Scrapes LinkedIn for employees (if company has LinkedIn URL)
    2. Enriches each employee with email
    3. Updates contacts in database
    """
    # Get company from database
    company = await db.fetchrow(
        "SELECT * FROM lead_companies WHERE id = $1",
        request.company_id
    )

    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    if not company.get('linkedin_company_url') and not company.get('domain'):
        raise HTTPException(
            status_code=400,
            detail="Company needs LinkedIn URL or domain for enrichment"
        )

    # Import LinkedIn collector
    from ...collectors.linkedin_employees import LinkedInEmployeeCollector

    results = {
        "company_id": request.company_id,
        "company_name": company.get('name'),
        "employees_found": 0,
        "emails_found": 0,
        "contacts": [],
    }

    # Get employees from LinkedIn if URL available
    if company.get('linkedin_company_url'):
        try:
            collector = LinkedInEmployeeCollector()

            if request.title_filters:
                employees = await collector.get_employees_by_title(
                    company_url=company['linkedin_company_url'],
                    title_filters=request.title_filters,
                    max_employees=request.max_contacts,
                )
            else:
                employees = await collector.get_decision_makers(
                    company_url=company['linkedin_company_url'],
                    max_results=request.max_contacts,
                )

            results["employees_found"] = len(employees)

            # Enrich each employee with email
            engine = WaterfallEnrichmentEngine(db=db)
            domain = company.get('domain') or company.get('website', '').replace('https://', '').replace('http://', '').split('/')[0]

            for emp in employees:
                if not emp.first_name or not emp.last_name:
                    continue

                input_data = EnrichmentInput(
                    first_name=emp.first_name,
                    last_name=emp.last_name,
                    company_domain=domain,
                    company_name=company.get('name'),
                    linkedin_url=emp.linkedin_url,
                    company_linkedin_url=company.get('linkedin_company_url'),
                )

                enrichment = await engine.enrich(input_data)

                contact_data = {
                    "first_name": emp.first_name,
                    "last_name": emp.last_name,
                    "full_name": emp.full_name,
                    "job_title": emp.job_title,
                    "linkedin_url": emp.linkedin_url,
                    "email": enrichment.email,
                    "email_confidence": enrichment.confidence,
                    "email_verified": enrichment.verified,
                }

                results["contacts"].append(contact_data)

                if enrichment.email:
                    results["emails_found"] += 1

                    # Save to database
                    await db.execute(
                        """
                        INSERT INTO lead_contacts (
                            company_id, first_name, last_name, full_name,
                            job_title, email, email_confidence, email_source,
                            linkedin_url, fingerprint
                        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                        ON CONFLICT (fingerprint) DO UPDATE SET
                            email = COALESCE(EXCLUDED.email, lead_contacts.email),
                            email_confidence = GREATEST(EXCLUDED.email_confidence, lead_contacts.email_confidence),
                            updated_at = NOW()
                        """,
                        company['id'],
                        emp.first_name,
                        emp.last_name,
                        emp.full_name,
                        emp.job_title,
                        enrichment.email,
                        enrichment.confidence,
                        enrichment.provider,
                        emp.linkedin_url,
                        f"email:{enrichment.email}" if enrichment.email else f"linkedin:{emp.linkedin_url}",
                    )

        except Exception as e:
            results["error"] = str(e)

    return results


@router.get("/stats")
async def get_enrichment_stats(db: DatabasePool = Depends(get_db)):
    """Get enrichment statistics."""
    stats = await db.fetch("SELECT * FROM lead_enrichment_stats")

    total_enriched = await db.fetchval(
        "SELECT COUNT(*) FROM lead_contacts WHERE email IS NOT NULL"
    )

    total_verified = await db.fetchval(
        "SELECT COUNT(*) FROM lead_contacts WHERE email_verified_method IS NOT NULL"
    )

    return {
        "total_contacts_with_email": total_enriched,
        "total_verified_emails": total_verified,
        "providers": [dict(s) for s in stats],
    }


@router.get("/domain-patterns/{domain}")
async def get_domain_patterns(
    domain: str,
    db: DatabasePool = Depends(get_db),
):
    """Get known email patterns for a domain."""
    patterns = await db.fetch(
        """
        SELECT pattern, pattern_name, confidence, sample_count, verified_count
        FROM lead_domain_patterns
        WHERE domain = $1
        ORDER BY confidence DESC
        """,
        domain
    )

    return {
        "domain": domain,
        "patterns": [dict(p) for p in patterns],
    }
