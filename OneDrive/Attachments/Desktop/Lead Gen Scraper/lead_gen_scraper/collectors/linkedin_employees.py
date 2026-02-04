"""
LinkedIn Employee Collector - Scrapes employee data from LinkedIn company pages via Apify
"""
from typing import Optional, List, Dict, Any
import re

from .apify_base import ApifyCollector
from .base import CollectedContact


# Job title patterns for seniority detection
SENIORITY_PATTERNS = {
    'C-Level': [
        r'\b(ceo|cto|cfo|coo|cmo|cio|chief)\b',
        r'\bco-?founder\b',
        r'\bfounder\b',
        r'\bpresident\b',
    ],
    'VP': [
        r'\bvp\b',
        r'\bvice\s+president\b',
        r'\bevp\b',
        r'\bsvp\b',
    ],
    'Director': [
        r'\bdirector\b',
        r'\bhead\s+of\b',
        r'\bprincipal\b',
    ],
    'Manager': [
        r'\bmanager\b',
        r'\blead\b',
        r'\bsupervisor\b',
        r'\bteam\s+lead\b',
    ],
    'Staff': [
        r'\banalyst\b',
        r'\bspecialist\b',
        r'\bcoordinator\b',
        r'\bassociate\b',
        r'\bengineer\b',
        r'\bdeveloper\b',
        r'\bdesigner\b',
    ],
}


def detect_seniority(job_title: str) -> str:
    """Detect seniority level from job title."""
    if not job_title:
        return 'Unknown'

    title_lower = job_title.lower()

    for seniority, patterns in SENIORITY_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, title_lower):
                return seniority

    return 'Unknown'


def is_decision_maker(job_title: str, seniority: str = None) -> bool:
    """Check if the person is likely a decision maker."""
    if seniority is None:
        seniority = detect_seniority(job_title)

    return seniority in ('C-Level', 'VP', 'Director')


def parse_name(full_name: str) -> Dict[str, str]:
    """Parse full name into first and last name."""
    if not full_name:
        return {'first_name': '', 'last_name': '', 'full_name': ''}

    # Clean the name
    name = full_name.strip()
    # Remove credentials/suffixes
    name = re.sub(r',?\s*(phd|md|mba|cpa|esq|jr|sr|ii|iii|iv)\.?$', '', name, flags=re.IGNORECASE)
    name = name.strip()

    parts = name.split()

    if len(parts) == 0:
        return {'first_name': '', 'last_name': '', 'full_name': full_name}
    elif len(parts) == 1:
        return {'first_name': parts[0], 'last_name': '', 'full_name': full_name}
    else:
        return {
            'first_name': parts[0],
            'last_name': parts[-1],
            'full_name': full_name
        }


class LinkedInEmployeeCollector(ApifyCollector):
    """
    Collects employee data from LinkedIn company pages.

    Uses Apify actor: caprolok/linkedin-employees-scraper
    """

    SOURCE_SLUG = "linkedin_employees"
    SOURCE_NAME = "LinkedIn Employees"
    ACTOR_ID = "caprolok/linkedin-employees-scraper"
    DEFAULT_TIMEOUT_SECS = 300  # 5 minutes

    async def get_employees(
        self,
        company_url: str,
        max_employees: int = 50,
        include_email_search: bool = False,
        **kwargs,
    ) -> List[CollectedContact]:
        """
        Get employees from a LinkedIn company page.

        Args:
            company_url: LinkedIn company URL (e.g., https://linkedin.com/company/acme)
            max_employees: Maximum employees to fetch
            include_email_search: Whether to search for emails (costs more)

        Returns:
            List of CollectedContact objects
        """
        # Normalize company URL
        if not company_url.startswith('http'):
            company_url = f"https://www.linkedin.com/company/{company_url}"

        run_input = {
            "urls": [company_url],
            "maxEmployees": max_employees,
            "searchEmails": include_email_search,
        }

        # Add any extra config
        run_input.update(kwargs.get("actor_input", {}))

        items = await self.run_actor(run_input)

        contacts = []
        for item in items:
            contact = self._parse_employee(item, company_url)
            if contact:
                contacts.append(contact)

        return contacts

    async def get_employees_by_title(
        self,
        company_url: str,
        title_filters: List[str] = None,
        max_employees: int = 50,
        **kwargs,
    ) -> List[CollectedContact]:
        """
        Get employees filtered by job title keywords.

        Args:
            company_url: LinkedIn company URL
            title_filters: List of title keywords (e.g., ['CEO', 'Founder', 'Director'])
            max_employees: Maximum employees per filter

        Returns:
            Filtered list of CollectedContact objects
        """
        all_contacts = await self.get_employees(
            company_url=company_url,
            max_employees=max_employees * 2,  # Get more to filter
            **kwargs,
        )

        if not title_filters:
            return all_contacts[:max_employees]

        # Build regex pattern for filtering
        pattern = '|'.join([re.escape(t) for t in title_filters])
        regex = re.compile(pattern, re.IGNORECASE)

        filtered = [
            c for c in all_contacts
            if c.job_title and regex.search(c.job_title)
        ]

        return filtered[:max_employees]

    async def get_decision_makers(
        self,
        company_url: str,
        max_results: int = 20,
        **kwargs,
    ) -> List[CollectedContact]:
        """
        Get decision makers (C-Level, VP, Directors) from a company.
        """
        contacts = await self.get_employees(
            company_url=company_url,
            max_employees=max_results * 3,
            **kwargs,
        )

        decision_makers = [
            c for c in contacts
            if is_decision_maker(c.job_title)
        ]

        return decision_makers[:max_results]

    def _parse_employee(
        self,
        item: Dict[str, Any],
        company_url: str
    ) -> Optional[CollectedContact]:
        """Parse Apify result into CollectedContact."""
        # Handle different output formats from different actors
        full_name = (
            item.get('fullName') or
            item.get('name') or
            item.get('profileName') or
            ''
        )

        if not full_name:
            return None

        name_parts = parse_name(full_name)

        job_title = (
            item.get('title') or
            item.get('jobTitle') or
            item.get('headline') or
            ''
        )

        seniority = detect_seniority(job_title)

        profile_url = (
            item.get('profileUrl') or
            item.get('linkedinUrl') or
            item.get('url') or
            ''
        )

        # Extract email if available
        email = item.get('email') or item.get('workEmail')

        return CollectedContact(
            source=self.SOURCE_SLUG,
            source_url=profile_url,
            first_name=name_parts['first_name'],
            last_name=name_parts['last_name'],
            full_name=name_parts['full_name'],
            job_title=job_title,
            department=item.get('department'),
            email=email,
            phone=item.get('phone'),
            linkedin_url=profile_url,
            raw_data={
                'company_url': company_url,
                'seniority': seniority,
                'is_decision_maker': is_decision_maker(job_title, seniority),
                'location': item.get('location'),
                'connections': item.get('connections'),
            },
        )

    async def search_companies(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        **kwargs,
    ) -> List:
        """Not implemented for employee collector."""
        raise NotImplementedError(
            "Use LinkedInCollector for company search, "
            "LinkedInEmployeeCollector for employee extraction"
        )


class LinkedInEmployeeCollectorAlt(ApifyCollector):
    """
    Alternative LinkedIn employee collector using scraper-engine actor.
    Supports email enrichment mode.
    """

    SOURCE_SLUG = "linkedin_employees_alt"
    SOURCE_NAME = "LinkedIn Employees (Alt)"
    ACTOR_ID = "scraper-engine/linkedin-company-employees-scraper"
    DEFAULT_TIMEOUT_SECS = 600

    async def get_employees_with_emails(
        self,
        company_urls: List[str],
        max_per_company: int = 50,
        **kwargs,
    ) -> List[CollectedContact]:
        """
        Get employees with email enrichment enabled.

        This actor performs email search independently of LinkedIn.
        """
        run_input = {
            "companyUrls": company_urls,
            "maxEmployeesPerCompany": max_per_company,
            "enrichEmails": True,
            "verifyEmails": True,
        }

        run_input.update(kwargs.get("actor_input", {}))

        items = await self.run_actor(run_input)

        contacts = []
        for item in items:
            contact = self._parse_employee_with_email(item)
            if contact:
                contacts.append(contact)

        return contacts

    def _parse_employee_with_email(
        self,
        item: Dict[str, Any]
    ) -> Optional[CollectedContact]:
        """Parse employee with email data."""
        full_name = item.get('fullName') or item.get('name') or ''

        if not full_name:
            return None

        name_parts = parse_name(full_name)
        job_title = item.get('title') or item.get('jobTitle') or ''
        seniority = detect_seniority(job_title)

        return CollectedContact(
            source=self.SOURCE_SLUG,
            source_url=item.get('profileUrl'),
            first_name=name_parts['first_name'],
            last_name=name_parts['last_name'],
            full_name=name_parts['full_name'],
            job_title=job_title,
            email=item.get('email') or item.get('workEmail'),
            phone=item.get('phone'),
            linkedin_url=item.get('profileUrl'),
            raw_data={
                'seniority': seniority,
                'is_decision_maker': is_decision_maker(job_title, seniority),
                'company_name': item.get('companyName'),
                'company_url': item.get('companyUrl'),
                'email_confidence': item.get('emailConfidence'),
                'email_verified': item.get('emailVerified'),
            },
        )

    async def search_companies(self, *args, **kwargs):
        raise NotImplementedError()
