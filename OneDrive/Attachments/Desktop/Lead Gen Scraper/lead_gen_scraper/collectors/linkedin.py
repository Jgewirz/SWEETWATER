"""
LinkedIn Collector - Scrapes LinkedIn company and people data via Apify
Best for B2B leads, agencies, and professional contacts
"""
from typing import Optional, List, Dict, Any

from .apify_base import ApifyCollector
from .base import CollectedCompany, CollectedContact


class LinkedInCompanyCollector(ApifyCollector):
    """Collects company data from LinkedIn via Apify"""

    SOURCE_SLUG = "linkedin_company"
    SOURCE_NAME = "LinkedIn Companies"
    ACTOR_ID = "curious_coder/linkedin-company-scraper"
    DEFAULT_TIMEOUT_SECS = 600

    async def search_companies(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        **kwargs,
    ) -> List[CollectedCompany]:
        """
        Search LinkedIn for companies.

        Args:
            query: Company search term (e.g., "marketing agency")
            location: Filter by location
            max_results: Maximum results to return
        """
        # Build LinkedIn search URL
        search_url = f"https://www.linkedin.com/search/results/companies/?keywords={query}"
        if location:
            # LinkedIn uses specific location filters
            search_url += f"&geoUrn={location}"

        run_input = {
            "startUrls": [{"url": search_url}],
            "maxItems": max_results,
        }

        # Alternative: direct company URLs
        company_urls = kwargs.get("company_urls", [])
        if company_urls:
            run_input["startUrls"] = [{"url": url} for url in company_urls]

        run_input.update(kwargs.get("actor_input", {}))

        items = await self.run_actor(run_input)

        companies = []
        for item in items[:max_results]:
            company = self._parse_item(item)
            if company:
                companies.append(company)

        return companies

    def _parse_item(self, item: Dict[str, Any]) -> Optional[CollectedCompany]:
        """Parse LinkedIn company result"""
        name = item.get("name") or item.get("companyName")
        if not name:
            return None

        # Location
        headquarters = item.get("headquarters") or item.get("location") or ""
        city = None
        state = None
        country = "USA"

        if headquarters:
            parts = [p.strip() for p in headquarters.split(",")]
            if len(parts) >= 2:
                city = parts[0]
                state = parts[1] if len(parts) > 1 else None
                country = parts[-1] if len(parts) > 2 else "USA"

        # Company info
        website = item.get("website") or item.get("companyUrl")
        domain = self._extract_domain(website)

        # Employee count
        employee_count = item.get("employeeCount") or item.get("staffCount")
        employee_range = None
        if employee_count:
            if isinstance(employee_count, int):
                if employee_count < 11:
                    employee_range = "1-10"
                elif employee_count < 51:
                    employee_range = "11-50"
                elif employee_count < 201:
                    employee_range = "51-200"
                elif employee_count < 501:
                    employee_range = "201-500"
                elif employee_count < 1001:
                    employee_range = "501-1000"
                else:
                    employee_range = "1000+"
            elif isinstance(employee_count, str):
                employee_range = employee_count

        # Industry
        industry = item.get("industry") or item.get("industries")
        if isinstance(industry, list):
            industry = industry[0] if industry else None

        # LinkedIn URL
        linkedin_url = item.get("linkedinUrl") or item.get("url")
        if linkedin_url and not linkedin_url.startswith("http"):
            linkedin_url = f"https://www.linkedin.com{linkedin_url}"

        company = CollectedCompany(
            name=name,
            source=self.SOURCE_SLUG,
            source_url=linkedin_url,
            city=city,
            state=state,
            country=country,
            domain=domain,
            website=website,
            industry=industry,
            employee_count_range=employee_range,
            linkedin_url=linkedin_url,
            raw_data=item,
        )

        return company


class LinkedInPeopleCollector(ApifyCollector):
    """Collects people/contact data from LinkedIn via Apify"""

    SOURCE_SLUG = "linkedin_people"
    SOURCE_NAME = "LinkedIn People"
    ACTOR_ID = "curious_coder/linkedin-profile-scraper"
    DEFAULT_TIMEOUT_SECS = 600

    async def search_contacts(
        self,
        company_name: Optional[str] = None,
        company_domain: Optional[str] = None,
        job_title: Optional[str] = None,
        location: Optional[str] = None,
        max_results: int = 50,
        **kwargs,
    ) -> List[CollectedContact]:
        """
        Search LinkedIn for people/contacts.

        Args:
            company_name: Filter by company name
            company_domain: Company domain (not directly supported)
            job_title: Filter by job title
            location: Filter by location
            max_results: Maximum results
        """
        # Build search query
        query_parts = []
        if company_name:
            query_parts.append(f'"{company_name}"')
        if job_title:
            query_parts.append(job_title)

        query = " ".join(query_parts) if query_parts else "marketing director"

        search_url = f"https://www.linkedin.com/search/results/people/?keywords={query}"

        run_input = {
            "startUrls": [{"url": search_url}],
            "maxItems": max_results,
        }

        # Direct profile URLs
        profile_urls = kwargs.get("profile_urls", [])
        if profile_urls:
            run_input["startUrls"] = [{"url": url} for url in profile_urls]

        run_input.update(kwargs.get("actor_input", {}))

        items = await self.run_actor(run_input)

        contacts = []
        for item in items[:max_results]:
            contact = self._parse_contact(item, company_name)
            if contact:
                contacts.append(contact)

        return contacts

    async def search_companies(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        **kwargs,
    ) -> List[CollectedCompany]:
        """Not the primary use - delegate to company collector"""
        return []

    def _parse_item(self, item: Dict[str, Any]) -> Optional[CollectedCompany]:
        """Not used for people collector"""
        return None

    def _parse_contact(
        self,
        item: Dict[str, Any],
        company_name: Optional[str] = None,
    ) -> Optional[CollectedContact]:
        """Parse LinkedIn people result"""
        full_name = item.get("fullName") or item.get("name")
        if not full_name:
            return None

        # Parse name
        first_name = item.get("firstName")
        last_name = item.get("lastName")
        if not first_name and full_name:
            parts = full_name.split(maxsplit=1)
            first_name = parts[0]
            last_name = parts[1] if len(parts) > 1 else ""

        # Job info
        job_title = item.get("headline") or item.get("title") or item.get("occupation")
        current_company = item.get("currentCompany") or item.get("company")

        # If headline contains company, try to parse
        if job_title and " at " in job_title:
            parts = job_title.split(" at ")
            job_title = parts[0].strip()
            if not current_company:
                current_company = parts[1].strip()

        # LinkedIn URL
        linkedin_url = item.get("linkedinUrl") or item.get("profileUrl") or item.get("url")
        if linkedin_url and not linkedin_url.startswith("http"):
            linkedin_url = f"https://www.linkedin.com{linkedin_url}"

        contact = CollectedContact(
            source=self.SOURCE_SLUG,
            source_url=linkedin_url,
            first_name=first_name,
            last_name=last_name,
            full_name=full_name,
            job_title=job_title,
            company_name=current_company or company_name,
            linkedin_url=linkedin_url,
            raw_data=item,
        )

        return contact
