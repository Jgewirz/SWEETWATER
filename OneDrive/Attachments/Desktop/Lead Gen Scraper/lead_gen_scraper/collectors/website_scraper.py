"""
Website Scraper - Extracts contact information from company websites via Apify
Best for finding emails and phone numbers from company sites
"""
from typing import Optional, List, Dict, Any

from .apify_base import ApifyCollector
from .base import CollectedCompany, CollectedContact


class WebsiteContactScraper(ApifyCollector):
    """Scrapes contact information from websites via Apify"""

    SOURCE_SLUG = "website_scraper"
    SOURCE_NAME = "Website Contact Scraper"
    ACTOR_ID = "apify/contact-info-scraper"
    DEFAULT_TIMEOUT_SECS = 300

    async def search_companies(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        **kwargs,
    ) -> List[CollectedCompany]:
        """
        Not the primary use case.
        Use scrape_websites instead.
        """
        # If query looks like a URL, treat it as a single website
        if "." in query and " " not in query:
            results = await self.scrape_websites([query])
            return results[:max_results]

        return []

    async def scrape_websites(
        self,
        urls: List[str],
        max_depth: int = 2,
        **kwargs,
    ) -> List[CollectedCompany]:
        """
        Scrape contact information from websites.

        Args:
            urls: List of website URLs to scrape
            max_depth: How deep to crawl (1 = homepage only)
        """
        # Normalize URLs
        normalized_urls = []
        for url in urls:
            if not url.startswith("http"):
                url = f"https://{url}"
            normalized_urls.append({"url": url})

        run_input = {
            "startUrls": normalized_urls,
            "maxRequestsPerCrawl": len(urls) * max_depth * 5,
            "maxCrawlingDepth": max_depth,
            "sameHostnameOnly": True,
        }

        run_input.update(kwargs.get("actor_input", {}))

        items = await self.run_actor(run_input)

        # Group by domain
        companies_by_domain: Dict[str, CollectedCompany] = {}

        for item in items:
            domain = self._extract_domain(item.get("url", ""))
            if not domain:
                continue

            if domain not in companies_by_domain:
                # Create new company entry
                company = self._parse_item(item)
                if company:
                    companies_by_domain[domain] = company
            else:
                # Merge data into existing
                self._merge_company_data(companies_by_domain[domain], item)

        return list(companies_by_domain.values())

    async def scrape_for_contacts(
        self,
        urls: List[str],
        max_depth: int = 2,
        **kwargs,
    ) -> List[CollectedContact]:
        """
        Scrape websites specifically for contact information.

        Args:
            urls: List of website URLs
            max_depth: Crawl depth
        """
        companies = await self.scrape_websites(urls, max_depth, **kwargs)

        all_contacts = []
        for company in companies:
            all_contacts.extend(company.contacts)

        return all_contacts

    def _parse_item(self, item: Dict[str, Any]) -> Optional[CollectedCompany]:
        """Parse website scraping result"""
        url = item.get("url", "")
        domain = self._extract_domain(url)

        if not domain:
            return None

        # Extract emails
        emails = item.get("emails") or []
        primary_email = emails[0] if emails else None

        # Filter out generic emails
        filtered_emails = [
            e for e in emails
            if not any(
                generic in e.lower()
                for generic in ["noreply", "no-reply", "donotreply", "support@", "info@"]
            )
        ]
        if filtered_emails:
            primary_email = filtered_emails[0]

        # Extract phones
        phones = item.get("phones") or item.get("phoneNumbers") or []
        primary_phone = phones[0] if phones else None

        # Social links
        social = item.get("socialProfiles") or item.get("socialLinks") or {}
        linkedin = None
        facebook = None
        twitter = None
        instagram = None

        if isinstance(social, dict):
            linkedin = social.get("linkedin")
            facebook = social.get("facebook")
            twitter = social.get("twitter")
            instagram = social.get("instagram")
        elif isinstance(social, list):
            for link in social:
                if isinstance(link, str):
                    if "linkedin.com" in link:
                        linkedin = link
                    elif "facebook.com" in link:
                        facebook = link
                    elif "twitter.com" in link or "x.com" in link:
                        twitter = link
                    elif "instagram.com" in link:
                        instagram = link

        # Try to get company name from page title
        title = item.get("pageTitle") or item.get("title") or ""
        company_name = title.split("|")[0].split("-")[0].strip()
        if not company_name or len(company_name) < 2:
            company_name = domain.split(".")[0].title()

        company = CollectedCompany(
            name=company_name,
            source=self.SOURCE_SLUG,
            source_url=url,
            domain=domain,
            website=f"https://{domain}",
            email=primary_email,
            phone=primary_phone,
            linkedin_url=linkedin,
            facebook_url=facebook,
            twitter_url=twitter,
            instagram_url=instagram,
            raw_data=item,
        )

        # Extract any person names found
        contacts = self._extract_contacts(item, company_name)
        company.contacts = contacts

        return company

    def _extract_contacts(
        self,
        item: Dict[str, Any],
        company_name: str,
    ) -> List[CollectedContact]:
        """Extract individual contacts from scraped data"""
        contacts = []

        # Check for structured contact data
        people = item.get("people") or item.get("contacts") or []

        for person in people:
            if isinstance(person, dict):
                contact = CollectedContact(
                    source=self.SOURCE_SLUG,
                    source_url=item.get("url"),
                    first_name=person.get("firstName"),
                    last_name=person.get("lastName"),
                    full_name=person.get("name") or person.get("fullName"),
                    email=person.get("email"),
                    phone=person.get("phone"),
                    job_title=person.get("title") or person.get("position"),
                    company_name=company_name,
                    linkedin_url=person.get("linkedinUrl"),
                    raw_data=person,
                )
                contacts.append(contact)

        return contacts

    def _merge_company_data(
        self,
        company: CollectedCompany,
        new_item: Dict[str, Any],
    ) -> None:
        """Merge additional scraped data into existing company"""
        # Add new emails
        new_emails = new_item.get("emails") or []
        if new_emails and not company.email:
            company.email = new_emails[0]

        # Add new phones
        new_phones = new_item.get("phones") or []
        if new_phones and not company.phone:
            company.phone = new_phones[0]

        # Add social links if missing
        social = new_item.get("socialProfiles") or {}
        if isinstance(social, dict):
            if not company.linkedin_url:
                company.linkedin_url = social.get("linkedin")
            if not company.facebook_url:
                company.facebook_url = social.get("facebook")
            if not company.twitter_url:
                company.twitter_url = social.get("twitter")
            if not company.instagram_url:
                company.instagram_url = social.get("instagram")

        # Add new contacts
        new_contacts = self._extract_contacts(new_item, company.name)
        company.contacts.extend(new_contacts)


class EmailFinderScraper(ApifyCollector):
    """Finds email addresses for people at companies"""

    SOURCE_SLUG = "email_finder"
    SOURCE_NAME = "Email Finder"
    ACTOR_ID = "epctex/email-finder"
    DEFAULT_TIMEOUT_SECS = 300

    async def find_emails(
        self,
        domain: str,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        **kwargs,
    ) -> List[str]:
        """
        Find email addresses for a domain or person.

        Args:
            domain: Company domain
            first_name: Person's first name (optional)
            last_name: Person's last name (optional)
        """
        run_input = {
            "domain": domain,
        }

        if first_name:
            run_input["firstName"] = first_name
        if last_name:
            run_input["lastName"] = last_name

        run_input.update(kwargs.get("actor_input", {}))

        items = await self.run_actor(run_input)

        emails = []
        for item in items:
            email = item.get("email")
            if email:
                emails.append(email)

        return emails

    async def search_companies(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        **kwargs,
    ) -> List[CollectedCompany]:
        """Not the primary use case for email finder"""
        return []

    def _parse_item(self, item: Dict[str, Any]) -> Optional[CollectedCompany]:
        """Not used for email finder"""
        return None
