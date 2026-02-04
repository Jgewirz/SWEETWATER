"""
Database Inserter - High-performance batch insert with deduplication
"""
import json
from typing import Optional, List, Dict, Any, Tuple
from uuid import UUID
import asyncpg

from ..lib.db import DatabasePool, db
from ..lib.fingerprint import LeadFingerprinter
from ..validation.scorer import LeadScorer
from ..validation.normalizer import DataNormalizer
from ..validation.deduplicator import LeadDeduplicator


class LeadDatabaseInserter:
    """
    Handles efficient insertion of leads into PostgreSQL with:
    - Deduplication via fingerprinting
    - Quality scoring
    - Data normalization
    - Batch operations
    """

    def __init__(self, database: Optional[DatabasePool] = None):
        self.db = database or db
        self.fingerprinter = LeadFingerprinter()
        self.scorer = LeadScorer()
        self.normalizer = DataNormalizer()
        self.deduplicator = LeadDeduplicator()
        self._initialized = False

    async def initialize(self) -> None:
        """Load existing fingerprints for deduplication"""
        if self._initialized:
            return

        async with self.db.acquire() as conn:
            # Load company fingerprints
            company_fps = await conn.fetch(
                "SELECT fingerprint FROM lead_companies WHERE status != 'invalid'"
            )
            company_list = [row["fingerprint"] for row in company_fps]

            # Load contact fingerprints
            contact_fps = await conn.fetch(
                "SELECT fingerprint FROM lead_contacts WHERE status != 'invalid'"
            )
            contact_list = [row["fingerprint"] for row in contact_fps]

        self.deduplicator.load_existing_fingerprints(company_list, contact_list)
        self._initialized = True

    async def insert_company(
        self,
        company: Dict[str, Any],
        niche_id: Optional[str] = None,
        source_id: Optional[str] = None,
        collection_run_id: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Insert a single company with deduplication.
        Returns (is_new, company_id)
        """
        await self.initialize()

        # Normalize data
        normalized = self.normalizer.normalize_company_data(company)

        # Check for duplicate
        is_dup, fingerprint = self.deduplicator.is_duplicate_company(
            name=normalized.get("name", ""),
            domain=normalized.get("domain"),
            address=normalized.get("address"),
            phone=normalized.get("phone"),
        )

        if is_dup:
            # Get existing company ID
            async with self.db.acquire() as conn:
                existing_id = await conn.fetchval(
                    "SELECT id FROM lead_companies WHERE fingerprint = $1",
                    fingerprint,
                )
            return False, str(existing_id) if existing_id else None

        # Calculate quality score
        quality_score = self.scorer.score_company(normalized)

        # Insert
        async with self.db.acquire() as conn:
            try:
                company_id = await conn.fetchval(
                    """
                    INSERT INTO lead_companies (
                        niche_id, name, domain, website, phone, email,
                        address, city, state, country, postal_code,
                        latitude, longitude, industry, sub_industry,
                        employee_count_range, revenue_range, founded_year, business_type,
                        linkedin_url, facebook_url, twitter_url, instagram_url,
                        google_rating, google_review_count, yelp_rating, yelp_review_count,
                        technologies, raw_data, fingerprint, quality_score
                    ) VALUES (
                        $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15,
                        $16, $17, $18, $19, $20, $21, $22, $23, $24, $25, $26, $27, $28,
                        $29, $30, $31
                    )
                    ON CONFLICT (fingerprint) DO NOTHING
                    RETURNING id
                    """,
                    niche_id,
                    normalized.get("name"),
                    normalized.get("domain"),
                    normalized.get("website"),
                    normalized.get("phone"),
                    normalized.get("email"),
                    normalized.get("address"),
                    normalized.get("city"),
                    normalized.get("state"),
                    normalized.get("country", "USA"),
                    normalized.get("postal_code"),
                    normalized.get("latitude"),
                    normalized.get("longitude"),
                    normalized.get("industry"),
                    normalized.get("sub_industry"),
                    normalized.get("employee_count_range"),
                    normalized.get("revenue_range"),
                    normalized.get("founded_year"),
                    normalized.get("business_type"),
                    normalized.get("linkedin_url"),
                    normalized.get("facebook_url"),
                    normalized.get("twitter_url"),
                    normalized.get("instagram_url"),
                    normalized.get("google_rating"),
                    normalized.get("google_review_count"),
                    normalized.get("yelp_rating"),
                    normalized.get("yelp_review_count"),
                    json.dumps(normalized.get("technologies", [])),
                    json.dumps(company.get("raw_data", {})),
                    fingerprint,
                    quality_score,
                )

                if company_id:
                    # Mark as seen
                    self.deduplicator.mark_company_seen(fingerprint)

                    # Record source attribution
                    if source_id:
                        await conn.execute(
                            """
                            INSERT INTO lead_source_attribution (
                                company_id, source_id, collection_run_id, source_url
                            ) VALUES ($1, $2, $3, $4)
                            """,
                            company_id,
                            source_id,
                            collection_run_id,
                            company.get("source_url"),
                        )

                    return True, str(company_id)

                return False, None

            except asyncpg.UniqueViolationError:
                return False, None

    async def insert_contact(
        self,
        contact: Dict[str, Any],
        company_id: Optional[str] = None,
        source_id: Optional[str] = None,
        collection_run_id: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Insert a single contact with deduplication.
        Returns (is_new, contact_id)
        """
        await self.initialize()

        # Normalize data
        normalized = self.normalizer.normalize_contact_data(contact)

        # Check for duplicate
        is_dup, fingerprint = self.deduplicator.is_duplicate_contact(
            email=normalized.get("email"),
            first_name=normalized.get("first_name"),
            last_name=normalized.get("last_name"),
            company_name=contact.get("company_name"),
            linkedin_url=normalized.get("linkedin_url"),
        )

        if is_dup:
            async with self.db.acquire() as conn:
                existing_id = await conn.fetchval(
                    "SELECT id FROM lead_contacts WHERE fingerprint = $1",
                    fingerprint,
                )
            return False, str(existing_id) if existing_id else None

        # Calculate quality score
        quality_score = self.scorer.score_contact(normalized)

        # Detect decision maker
        is_decision_maker = self._is_decision_maker(normalized)

        # Insert
        async with self.db.acquire() as conn:
            try:
                contact_id = await conn.fetchval(
                    """
                    INSERT INTO lead_contacts (
                        company_id, source_id, first_name, last_name, full_name,
                        job_title, department, seniority_level,
                        email, email_status, phone, phone_type, phone_status,
                        linkedin_url, twitter_handle,
                        raw_data, fingerprint, quality_score, is_decision_maker
                    ) VALUES (
                        $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13,
                        $14, $15, $16, $17, $18, $19
                    )
                    ON CONFLICT (fingerprint) DO NOTHING
                    RETURNING id
                    """,
                    company_id,
                    source_id,
                    normalized.get("first_name"),
                    normalized.get("last_name"),
                    normalized.get("full_name"),
                    normalized.get("job_title"),
                    normalized.get("department"),
                    normalized.get("seniority_level", "Unknown"),
                    normalized.get("email"),
                    "unknown",
                    normalized.get("phone"),
                    normalized.get("phone_type"),
                    "unknown",
                    normalized.get("linkedin_url"),
                    normalized.get("twitter_handle"),
                    json.dumps(contact.get("raw_data", {})),
                    fingerprint,
                    quality_score,
                    is_decision_maker,
                )

                if contact_id:
                    self.deduplicator.mark_contact_seen(fingerprint)

                    if source_id:
                        await conn.execute(
                            """
                            INSERT INTO lead_source_attribution (
                                contact_id, source_id, collection_run_id, source_url
                            ) VALUES ($1, $2, $3, $4)
                            """,
                            contact_id,
                            source_id,
                            collection_run_id,
                            contact.get("source_url"),
                        )

                    return True, str(contact_id)

                return False, None

            except asyncpg.UniqueViolationError:
                return False, None

    async def insert_batch(
        self,
        companies: List[Dict[str, Any]],
        niche_id: Optional[str] = None,
        source_id: Optional[str] = None,
        collection_run_id: Optional[str] = None,
    ) -> Dict[str, int]:
        """
        Insert batch of companies.
        Returns stats dict.
        """
        stats = {
            "total": len(companies),
            "new": 0,
            "duplicates": 0,
            "errors": 0,
        }

        for company in companies:
            try:
                is_new, _ = await self.insert_company(
                    company,
                    niche_id=niche_id,
                    source_id=source_id,
                    collection_run_id=collection_run_id,
                )

                if is_new:
                    stats["new"] += 1
                else:
                    stats["duplicates"] += 1

            except Exception as e:
                stats["errors"] += 1
                print(f"[Inserter] Error inserting company: {e}")

        return stats

    def _is_decision_maker(self, contact: Dict[str, Any]) -> bool:
        """Check if contact is a decision maker"""
        seniority = (contact.get("seniority_level") or "").lower()
        title = (contact.get("job_title") or "").lower()

        decision_maker_signals = [
            "c-level", "vp", "director",
            "ceo", "cto", "cfo", "coo", "cmo",
            "founder", "owner", "president", "partner",
            "vice president", "head of", "managing",
        ]

        return (
            seniority in ("c-level", "vp", "director")
            or any(signal in title for signal in decision_maker_signals)
        )

    def get_stats(self) -> Dict[str, int]:
        """Get deduplication stats"""
        return self.deduplicator.get_stats()
