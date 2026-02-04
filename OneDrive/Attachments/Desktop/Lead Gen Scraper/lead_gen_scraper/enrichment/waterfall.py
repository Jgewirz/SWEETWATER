"""
Waterfall Enrichment Engine - Sequential email enrichment through multiple providers
"""
import asyncio
import time
from typing import Optional, List, Dict, Any, Protocol
from dataclasses import dataclass, field
from abc import ABC, abstractmethod
import logging

from .pattern_generator import PatternGenerator, generate_email_permutations
from .email_verifier import EmailVerifier, VerificationResult

logger = logging.getLogger(__name__)


@dataclass
class EnrichmentResult:
    """Result of an enrichment attempt."""
    email: Optional[str] = None
    confidence: float = 0.0
    verified: bool = False
    verification_result: Optional[VerificationResult] = None
    source: str = 'unknown'
    provider: str = 'unknown'
    latency_ms: int = 0
    credits_used: float = 0.0
    error: Optional[str] = None
    all_candidates: List[Dict] = field(default_factory=list)


@dataclass
class EnrichmentInput:
    """Input for enrichment request."""
    first_name: str
    last_name: str
    company_domain: str
    company_name: Optional[str] = None
    linkedin_url: Optional[str] = None
    company_linkedin_url: Optional[str] = None
    website_url: Optional[str] = None
    existing_emails: List[str] = field(default_factory=list)


class EnrichmentProvider(ABC):
    """Abstract base class for enrichment providers."""

    slug: str = "base"
    name: str = "Base Provider"
    provider_type: str = "unknown"
    priority: int = 100
    cost_per_lookup: float = 0.0
    is_active: bool = True

    @abstractmethod
    async def find_email(self, input_data: EnrichmentInput) -> EnrichmentResult:
        """Find email for a contact."""
        pass

    def __repr__(self):
        return f"<{self.__class__.__name__} slug={self.slug} priority={self.priority}>"


class PatternEnrichmentProvider(EnrichmentProvider):
    """
    Generates email permutations based on common patterns.
    Free, fast, but unverified.
    """

    slug = "pattern_generator"
    name = "Email Pattern Generator"
    provider_type = "pattern"
    priority = 10
    cost_per_lookup = 0.0

    def __init__(self, db=None, verifier: EmailVerifier = None):
        self.pattern_gen = PatternGenerator(db)
        self.verifier = verifier or EmailVerifier(smtp_enabled=False)

    async def find_email(self, input_data: EnrichmentInput) -> EnrichmentResult:
        """Generate and optionally verify email permutations."""
        start_time = time.time()

        permutations = await self.pattern_gen.generate_emails(
            first_name=input_data.first_name,
            last_name=input_data.last_name,
            domain=input_data.company_domain,
        )

        if not permutations:
            return EnrichmentResult(
                source='pattern',
                provider=self.slug,
                error="Could not generate email permutations",
                latency_ms=int((time.time() - start_time) * 1000),
            )

        # Verify top candidates
        best_result = None
        all_candidates = []

        for perm in permutations[:5]:  # Check top 5
            email = perm['email']

            # Quick MX verification
            verification = await self.verifier.verify(email)

            candidate = {
                'email': email,
                'pattern': perm['pattern'],
                'verified': verification.is_valid,
                'confidence': verification.confidence if verification.is_valid else 0.3,
            }
            all_candidates.append(candidate)

            if verification.is_valid and (
                best_result is None or
                verification.confidence > best_result.confidence
            ):
                best_result = EnrichmentResult(
                    email=email,
                    confidence=verification.confidence,
                    verified=verification.is_valid,
                    verification_result=verification,
                    source='pattern',
                    provider=self.slug,
                )

        latency = int((time.time() - start_time) * 1000)

        if best_result:
            best_result.latency_ms = latency
            best_result.all_candidates = all_candidates
            return best_result

        # Return best guess even if not verified
        return EnrichmentResult(
            email=permutations[0]['email'],
            confidence=0.3,
            verified=False,
            source='pattern_guess',
            provider=self.slug,
            latency_ms=latency,
            all_candidates=all_candidates,
        )


class HunterIOProvider(EnrichmentProvider):
    """
    Hunter.io API integration for email finding.
    """

    slug = "hunter_io"
    name = "Hunter.io"
    provider_type = "api"
    priority = 40
    cost_per_lookup = 0.03

    def __init__(self, api_key: str = None):
        import os
        self.api_key = api_key or os.getenv('HUNTER_API_KEY')
        self.base_url = "https://api.hunter.io/v2"

    async def find_email(self, input_data: EnrichmentInput) -> EnrichmentResult:
        """Find email using Hunter.io API."""
        if not self.api_key:
            return EnrichmentResult(
                provider=self.slug,
                error="Hunter.io API key not configured",
            )

        import httpx

        start_time = time.time()

        try:
            async with httpx.AsyncClient() as client:
                # Use email-finder endpoint
                response = await client.get(
                    f"{self.base_url}/email-finder",
                    params={
                        "domain": input_data.company_domain,
                        "first_name": input_data.first_name,
                        "last_name": input_data.last_name,
                        "api_key": self.api_key,
                    },
                    timeout=30.0,
                )

                latency = int((time.time() - start_time) * 1000)

                if response.status_code == 200:
                    data = response.json().get('data', {})
                    email = data.get('email')

                    if email:
                        confidence = data.get('score', 50) / 100

                        return EnrichmentResult(
                            email=email,
                            confidence=confidence,
                            verified=data.get('verification', {}).get('status') == 'valid',
                            source='hunter_io',
                            provider=self.slug,
                            latency_ms=latency,
                            credits_used=self.cost_per_lookup,
                        )

                    return EnrichmentResult(
                        provider=self.slug,
                        latency_ms=latency,
                        credits_used=self.cost_per_lookup,
                        error="No email found",
                    )

                return EnrichmentResult(
                    provider=self.slug,
                    latency_ms=latency,
                    error=f"API error: {response.status_code}",
                )

        except Exception as e:
            return EnrichmentResult(
                provider=self.slug,
                latency_ms=int((time.time() - start_time) * 1000),
                error=str(e),
            )


class LinkedInEnrichmentProvider(EnrichmentProvider):
    """
    LinkedIn scraping via Apify for employee email discovery.
    """

    slug = "linkedin_employees"
    name = "LinkedIn Employees Scraper"
    provider_type = "scraper"
    priority = 30
    cost_per_lookup = 0.01

    def __init__(self, apify_token: str = None):
        import os
        self.apify_token = apify_token or os.getenv('APIFY_API_TOKEN')

    async def find_email(self, input_data: EnrichmentInput) -> EnrichmentResult:
        """Find email via LinkedIn employee scraping."""
        if not self.apify_token:
            return EnrichmentResult(
                provider=self.slug,
                error="Apify token not configured",
            )

        if not input_data.company_linkedin_url:
            return EnrichmentResult(
                provider=self.slug,
                error="Company LinkedIn URL required",
            )

        from ..collectors.linkedin_employees import LinkedInEmployeeCollector

        start_time = time.time()

        try:
            collector = LinkedInEmployeeCollector(api_token=self.apify_token)

            employees = await collector.get_employees(
                company_url=input_data.company_linkedin_url,
                max_employees=20,
                include_email_search=True,
            )

            latency = int((time.time() - start_time) * 1000)

            # Find matching employee
            target_name = f"{input_data.first_name} {input_data.last_name}".lower()

            for emp in employees:
                emp_name = (emp.full_name or '').lower()
                if (
                    target_name in emp_name or
                    emp_name in target_name or
                    (emp.first_name and emp.first_name.lower() == input_data.first_name.lower())
                ):
                    if emp.email:
                        return EnrichmentResult(
                            email=emp.email,
                            confidence=0.85,
                            verified=False,
                            source='linkedin',
                            provider=self.slug,
                            latency_ms=latency,
                            credits_used=self.cost_per_lookup,
                        )

            return EnrichmentResult(
                provider=self.slug,
                latency_ms=latency,
                credits_used=self.cost_per_lookup,
                error="Employee not found or no email",
            )

        except Exception as e:
            return EnrichmentResult(
                provider=self.slug,
                latency_ms=int((time.time() - start_time) * 1000),
                error=str(e),
            )


class WebsiteEnrichmentProvider(EnrichmentProvider):
    """
    Website scraping for contact discovery.
    """

    slug = "website_scraper"
    name = "Website Contact Scraper"
    provider_type = "scraper"
    priority = 20
    cost_per_lookup = 0.001

    def __init__(self, apify_token: str = None):
        import os
        self.apify_token = apify_token or os.getenv('APIFY_API_TOKEN')

    async def find_email(self, input_data: EnrichmentInput) -> EnrichmentResult:
        """Find email from company website."""
        if not self.apify_token:
            return EnrichmentResult(
                provider=self.slug,
                error="Apify token not configured",
            )

        website = input_data.website_url or f"https://{input_data.company_domain}"

        from ..collectors.website_contacts import WebsiteContactCollector

        start_time = time.time()

        try:
            collector = WebsiteContactCollector(api_token=self.apify_token)

            result = await collector.scrape_contacts(
                website_url=website,
                max_pages=5,
                crawl_team_pages=True,
            )

            latency = int((time.time() - start_time) * 1000)

            # Look for matching contact
            target_name = f"{input_data.first_name} {input_data.last_name}".lower()

            for contact in result.get('contacts', []):
                contact_name = (contact.full_name or '').lower()
                if target_name in contact_name and contact.email:
                    return EnrichmentResult(
                        email=contact.email,
                        confidence=0.8,
                        verified=False,
                        source='website',
                        provider=self.slug,
                        latency_ms=latency,
                        credits_used=self.cost_per_lookup,
                    )

            # Check all emails found
            all_emails = result.get('emails', [])
            if all_emails:
                # Try to match by name pattern
                for email in all_emails:
                    local = email.split('@')[0].lower()
                    first = input_data.first_name.lower()
                    last = input_data.last_name.lower()

                    if first in local or last in local:
                        return EnrichmentResult(
                            email=email,
                            confidence=0.6,
                            verified=False,
                            source='website',
                            provider=self.slug,
                            latency_ms=latency,
                            credits_used=self.cost_per_lookup,
                        )

            return EnrichmentResult(
                provider=self.slug,
                latency_ms=latency,
                credits_used=self.cost_per_lookup,
                error="No matching email found",
            )

        except Exception as e:
            return EnrichmentResult(
                provider=self.slug,
                latency_ms=int((time.time() - start_time) * 1000),
                error=str(e),
            )


class WaterfallEnrichmentEngine:
    """
    Sequential email enrichment through multiple providers.
    Stops when a verified email is found or all providers exhausted.
    """

    def __init__(
        self,
        providers: List[EnrichmentProvider] = None,
        min_confidence: float = 0.7,
        verify_results: bool = True,
        db=None,
    ):
        self.providers = providers or self._default_providers(db)
        self.providers = sorted(self.providers, key=lambda p: p.priority)
        self.min_confidence = min_confidence
        self.verify_results = verify_results
        self.verifier = EmailVerifier(smtp_enabled=True)
        self.db = db

    def _default_providers(self, db=None) -> List[EnrichmentProvider]:
        """Create default provider list."""
        return [
            PatternEnrichmentProvider(db=db),
            WebsiteEnrichmentProvider(),
            LinkedInEnrichmentProvider(),
            HunterIOProvider(),
        ]

    async def enrich(self, input_data: EnrichmentInput) -> EnrichmentResult:
        """
        Attempt enrichment through waterfall of providers.

        Stops when:
        - A verified email with confidence >= min_confidence is found
        - All providers have been tried
        """
        all_results = []
        best_result = None

        for provider in self.providers:
            if not provider.is_active:
                continue

            logger.info(f"Trying provider: {provider.name}")

            try:
                result = await provider.find_email(input_data)
                all_results.append({
                    'provider': provider.slug,
                    'result': result,
                })

                if result.email:
                    # Verify if enabled and not already verified
                    if self.verify_results and not result.verified:
                        verification = await self.verifier.verify(result.email)
                        result.verified = verification.is_valid
                        result.verification_result = verification
                        result.confidence = max(result.confidence, verification.confidence)

                    # Update best result
                    if best_result is None or result.confidence > best_result.confidence:
                        best_result = result

                    # Stop if we have high confidence verified email
                    if result.verified and result.confidence >= self.min_confidence:
                        logger.info(f"Found verified email via {provider.name}: {result.email}")
                        break

            except Exception as e:
                logger.error(f"Provider {provider.name} failed: {e}")
                all_results.append({
                    'provider': provider.slug,
                    'error': str(e),
                })

        # Log enrichment attempt
        if self.db and best_result:
            await self._log_enrichment(input_data, best_result, all_results)

        return best_result or EnrichmentResult(
            error="No email found from any provider",
            all_candidates=[r for r in all_results if 'result' in r],
        )

    async def enrich_batch(
        self,
        inputs: List[EnrichmentInput],
        concurrency: int = 3,
    ) -> List[EnrichmentResult]:
        """
        Enrich multiple contacts with concurrency control.
        """
        semaphore = asyncio.Semaphore(concurrency)

        async def enrich_with_semaphore(input_data: EnrichmentInput):
            async with semaphore:
                return await self.enrich(input_data)

        tasks = [enrich_with_semaphore(inp) for inp in inputs]
        return await asyncio.gather(*tasks)

    async def _log_enrichment(
        self,
        input_data: EnrichmentInput,
        result: EnrichmentResult,
        all_results: List[Dict],
    ) -> None:
        """Log enrichment attempt to database."""
        if not self.db:
            return

        try:
            await self.db.execute(
                """
                INSERT INTO lead_enrichment_log (
                    request_type, input_data, output_data,
                    success, email_found, confidence,
                    credits_used, latency_ms
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                """,
                'email_find',
                {
                    'first_name': input_data.first_name,
                    'last_name': input_data.last_name,
                    'domain': input_data.company_domain,
                },
                {
                    'email': result.email,
                    'provider': result.provider,
                    'all_providers_tried': [r['provider'] for r in all_results],
                },
                result.email is not None,
                result.email,
                result.confidence,
                result.credits_used,
                result.latency_ms,
            )
        except Exception as e:
            logger.error(f"Failed to log enrichment: {e}")
