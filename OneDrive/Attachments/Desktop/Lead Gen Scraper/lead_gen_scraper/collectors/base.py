"""
Base Collector - Abstract class for all data source collectors
Defines the common interface and data structures
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any, AsyncGenerator
import asyncio
from datetime import datetime


@dataclass
class CollectedCompany:
    """Standardized company data from any source"""

    name: str
    source: str
    source_url: Optional[str] = None

    # Location
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: str = "USA"
    postal_code: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    # Contact info
    domain: Optional[str] = None
    website: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None

    # Business info
    industry: Optional[str] = None
    sub_industry: Optional[str] = None
    employee_count_range: Optional[str] = None
    business_type: Optional[str] = None

    # Ratings
    google_rating: Optional[float] = None
    google_review_count: Optional[int] = None
    yelp_rating: Optional[float] = None
    yelp_review_count: Optional[int] = None

    # Social
    linkedin_url: Optional[str] = None
    facebook_url: Optional[str] = None
    twitter_url: Optional[str] = None
    instagram_url: Optional[str] = None

    # Tech stack
    technologies: List[str] = field(default_factory=list)

    # Raw data for debugging
    raw_data: Optional[Dict[str, Any]] = None

    # Contacts found for this company
    contacts: List["CollectedContact"] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            "name": self.name,
            "source": self.source,
            "source_url": self.source_url,
            "address": self.address,
            "city": self.city,
            "state": self.state,
            "country": self.country,
            "postal_code": self.postal_code,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "domain": self.domain,
            "website": self.website,
            "phone": self.phone,
            "email": self.email,
            "industry": self.industry,
            "sub_industry": self.sub_industry,
            "employee_count_range": self.employee_count_range,
            "business_type": self.business_type,
            "google_rating": self.google_rating,
            "google_review_count": self.google_review_count,
            "yelp_rating": self.yelp_rating,
            "yelp_review_count": self.yelp_review_count,
            "linkedin_url": self.linkedin_url,
            "facebook_url": self.facebook_url,
            "twitter_url": self.twitter_url,
            "instagram_url": self.instagram_url,
            "technologies": self.technologies,
            "raw_data": self.raw_data,
        }


@dataclass
class CollectedContact:
    """Standardized contact data from any source"""

    source: str
    source_url: Optional[str] = None

    # Name
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    full_name: Optional[str] = None

    # Position
    job_title: Optional[str] = None
    department: Optional[str] = None
    company_name: Optional[str] = None

    # Contact info
    email: Optional[str] = None
    phone: Optional[str] = None

    # Social
    linkedin_url: Optional[str] = None
    twitter_handle: Optional[str] = None

    # Raw data
    raw_data: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            "source": self.source,
            "source_url": self.source_url,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "full_name": self.full_name,
            "job_title": self.job_title,
            "department": self.department,
            "company_name": self.company_name,
            "email": self.email,
            "phone": self.phone,
            "linkedin_url": self.linkedin_url,
            "twitter_handle": self.twitter_handle,
            "raw_data": self.raw_data,
        }


@dataclass
class CollectionResult:
    """Result of a collection run"""

    companies: List[CollectedCompany]
    contacts: List[CollectedContact]
    source: str
    query: str
    location: Optional[str]
    started_at: datetime
    completed_at: datetime
    errors: List[str] = field(default_factory=list)

    @property
    def duration_seconds(self) -> float:
        return (self.completed_at - self.started_at).total_seconds()


class BaseCollector(ABC):
    """Abstract base class for all collectors"""

    SOURCE_SLUG: str = "base"
    SOURCE_NAME: str = "Base Collector"
    RATE_LIMIT_PER_MINUTE: int = 60
    RATE_LIMIT_PER_HOUR: int = 1000

    def __init__(self):
        self.request_count = 0
        self.last_request_time: Optional[datetime] = None
        self._rate_limit_lock = asyncio.Lock()

    @abstractmethod
    async def search_companies(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        **kwargs,
    ) -> List[CollectedCompany]:
        """
        Search for companies matching query.
        Returns list of CollectedCompany objects.
        """
        pass

    async def search_contacts(
        self,
        company_name: Optional[str] = None,
        company_domain: Optional[str] = None,
        **kwargs,
    ) -> List[CollectedContact]:
        """
        Search for contacts at a company.
        Override in subclasses that support contact search.
        """
        return []

    async def get_company_details(
        self,
        identifier: str,
    ) -> Optional[CollectedCompany]:
        """
        Get detailed info for a specific company.
        Override in subclasses that support this.
        """
        return None

    async def collect(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        **kwargs,
    ) -> CollectionResult:
        """
        Main collection method.
        Wraps search_companies with timing and error handling.
        """
        started_at = datetime.utcnow()
        errors = []

        try:
            companies = await self.search_companies(
                query=query,
                location=location,
                max_results=max_results,
                **kwargs,
            )
        except Exception as e:
            companies = []
            errors.append(str(e))

        # Collect all contacts from companies
        all_contacts = []
        for company in companies:
            all_contacts.extend(company.contacts)

        completed_at = datetime.utcnow()

        return CollectionResult(
            companies=companies,
            contacts=all_contacts,
            source=self.SOURCE_SLUG,
            query=query,
            location=location,
            started_at=started_at,
            completed_at=completed_at,
            errors=errors,
        )

    async def collect_batch(
        self,
        queries: List[str],
        location: Optional[str] = None,
        max_per_query: int = 50,
        **kwargs,
    ) -> List[CollectedCompany]:
        """Collect companies for multiple queries"""
        all_companies = []

        for query in queries:
            result = await self.collect(
                query=query,
                location=location,
                max_results=max_per_query,
                **kwargs,
            )
            all_companies.extend(result.companies)

        return all_companies

    def _extract_domain(self, url: str) -> Optional[str]:
        """Extract domain from URL"""
        if not url:
            return None

        from urllib.parse import urlparse

        try:
            parsed = urlparse(url if "://" in url else f"https://{url}")
            domain = parsed.netloc.lower()
            if domain.startswith("www."):
                domain = domain[4:]
            return domain or None
        except Exception:
            return None
