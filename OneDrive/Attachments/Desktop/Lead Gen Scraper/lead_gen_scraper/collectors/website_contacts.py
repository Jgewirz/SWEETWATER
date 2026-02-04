"""
Website Contact Collector - Scrapes contact info from company websites
"""
from typing import Optional, List, Dict, Any
import re
from urllib.parse import urljoin, urlparse

from .apify_base import ApifyCollector
from .base import CollectedCompany, CollectedContact


# Pages likely to contain team/contact info
TEAM_PAGE_PATTERNS = [
    r'/team',
    r'/about',
    r'/about-us',
    r'/our-team',
    r'/leadership',
    r'/management',
    r'/people',
    r'/staff',
    r'/contact',
    r'/who-we-are',
    r'/meet-the-team',
    r'/founders',
    r'/executives',
]


def is_team_page_url(url: str) -> bool:
    """Check if URL is likely a team/about page."""
    url_lower = url.lower()
    for pattern in TEAM_PAGE_PATTERNS:
        if re.search(pattern, url_lower):
            return True
    return False


def extract_emails_from_text(text: str) -> List[str]:
    """Extract email addresses from text."""
    if not text:
        return []

    pattern = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
    emails = re.findall(pattern, text)

    # Filter out common non-email patterns
    filtered = []
    for email in emails:
        email_lower = email.lower()
        # Skip image files
        if any(email_lower.endswith(ext) for ext in ['.png', '.jpg', '.gif', '.svg']):
            continue
        # Skip example emails
        if 'example.com' in email_lower or 'test.com' in email_lower:
            continue
        filtered.append(email)

    return list(set(filtered))


def extract_phones_from_text(text: str) -> List[str]:
    """Extract phone numbers from text."""
    if not text:
        return []

    # Various phone patterns
    patterns = [
        r'\+?1?[-.\s]?\(?[0-9]{3}\)?[-.\s]?[0-9]{3}[-.\s]?[0-9]{4}',
        r'\+[0-9]{1,3}[-.\s]?[0-9]{2,4}[-.\s]?[0-9]{3,4}[-.\s]?[0-9]{3,4}',
    ]

    phones = []
    for pattern in patterns:
        matches = re.findall(pattern, text)
        phones.extend(matches)

    return list(set(phones))


class WebsiteContactCollector(ApifyCollector):
    """
    Collects contact information from company websites.

    Uses Apify actor: vdrmota/contact-info-scraper
    """

    SOURCE_SLUG = "website_contacts"
    SOURCE_NAME = "Website Contact Scraper"
    ACTOR_ID = "vdrmota/contact-info-scraper"
    DEFAULT_TIMEOUT_SECS = 300

    async def scrape_contacts(
        self,
        website_url: str,
        max_pages: int = 10,
        crawl_team_pages: bool = True,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Scrape contact information from a website.

        Args:
            website_url: Website URL to scrape
            max_pages: Maximum pages to crawl
            crawl_team_pages: Prioritize team/about pages

        Returns:
            Dict with 'emails', 'phones', 'social_profiles', 'contacts'
        """
        # Ensure URL has protocol
        if not website_url.startswith('http'):
            website_url = f"https://{website_url}"

        # Build start URLs
        start_urls = [website_url]

        # Add common team page URLs if enabled
        if crawl_team_pages:
            base = website_url.rstrip('/')
            for pattern in TEAM_PAGE_PATTERNS[:5]:  # Top 5 patterns
                start_urls.append(f"{base}{pattern}")

        run_input = {
            "startUrls": [{"url": url} for url in start_urls],
            "maxRequestsPerCrawl": max_pages,
            "maxCrawlingDepth": 2,
            "extractEmails": True,
            "extractPhoneNumbers": True,
            "extractSocials": True,
        }

        run_input.update(kwargs.get("actor_input", {}))

        items = await self.run_actor(run_input)

        return self._aggregate_results(items, website_url)

    async def scrape_team_page(
        self,
        website_url: str,
        **kwargs,
    ) -> List[CollectedContact]:
        """
        Scrape team/about page for individual contacts.
        """
        result = await self.scrape_contacts(
            website_url=website_url,
            max_pages=5,
            crawl_team_pages=True,
            **kwargs,
        )

        return result.get('contacts', [])

    async def enrich_company(
        self,
        company: CollectedCompany,
        **kwargs,
    ) -> CollectedCompany:
        """
        Enrich a company record with contact info from website.
        """
        if not company.website:
            return company

        result = await self.scrape_contacts(
            website_url=company.website,
            max_pages=5,
            **kwargs,
        )

        # Update company with found info
        if not company.email and result.get('emails'):
            # Prefer non-generic emails
            emails = result['emails']
            personal_emails = [e for e in emails if not self._is_generic_email(e)]
            company.email = personal_emails[0] if personal_emails else emails[0]

        if not company.phone and result.get('phones'):
            company.phone = result['phones'][0]

        if not company.linkedin_url and result.get('linkedin'):
            company.linkedin_url = result['linkedin']

        if not company.facebook_url and result.get('facebook'):
            company.facebook_url = result['facebook']

        if not company.twitter_url and result.get('twitter'):
            company.twitter_url = result['twitter']

        if not company.instagram_url and result.get('instagram'):
            company.instagram_url = result['instagram']

        # Add discovered contacts
        company.contacts.extend(result.get('contacts', []))

        return company

    def _aggregate_results(
        self,
        items: List[Dict],
        source_url: str
    ) -> Dict[str, Any]:
        """Aggregate results from multiple pages."""
        all_emails = set()
        all_phones = set()
        social_profiles = {}
        contacts = []

        for item in items:
            # Collect emails
            emails = item.get('emails', [])
            if isinstance(emails, list):
                all_emails.update(emails)

            # Collect phones
            phones = item.get('phoneNumbers', []) or item.get('phones', [])
            if isinstance(phones, list):
                all_phones.update(phones)

            # Collect social profiles
            for key in ['linkedin', 'facebook', 'twitter', 'instagram', 'youtube']:
                url = item.get(key) or item.get(f'{key}Url')
                if url and key not in social_profiles:
                    social_profiles[key] = url

            # Try to extract individual contacts
            page_contacts = self._extract_contacts_from_page(item, source_url)
            contacts.extend(page_contacts)

        return {
            'emails': list(all_emails),
            'phones': list(all_phones),
            'contacts': contacts,
            **social_profiles,
        }

    def _extract_contacts_from_page(
        self,
        item: Dict[str, Any],
        source_url: str
    ) -> List[CollectedContact]:
        """Try to extract individual contacts from page data."""
        contacts = []

        # Some scrapers return structured contact data
        if 'contacts' in item:
            for c in item['contacts']:
                contact = CollectedContact(
                    source=self.SOURCE_SLUG,
                    source_url=item.get('url', source_url),
                    first_name=c.get('firstName'),
                    last_name=c.get('lastName'),
                    full_name=c.get('name'),
                    job_title=c.get('title') or c.get('position'),
                    email=c.get('email'),
                    phone=c.get('phone'),
                    linkedin_url=c.get('linkedin'),
                )
                contacts.append(contact)

        # If we have emails with names nearby
        if 'emailsWithContext' in item:
            for ec in item['emailsWithContext']:
                contact = CollectedContact(
                    source=self.SOURCE_SLUG,
                    source_url=item.get('url', source_url),
                    email=ec.get('email'),
                    full_name=ec.get('nearbyName'),
                    job_title=ec.get('nearbyTitle'),
                )
                if contact.email:
                    contacts.append(contact)

        return contacts

    def _is_generic_email(self, email: str) -> bool:
        """Check if email is generic/role-based."""
        if not email:
            return True

        generic_prefixes = [
            'info', 'contact', 'support', 'sales', 'admin', 'help',
            'hello', 'team', 'office', 'billing', 'hr', 'jobs',
        ]

        local_part = email.split('@')[0].lower()
        return local_part in generic_prefixes

    async def search_companies(self, *args, **kwargs):
        """Not implemented for contact scraper."""
        raise NotImplementedError("Use GoogleMapsCollector for company search")


class ContactInfoScraper(ApifyCollector):
    """
    Generic contact info scraper for any URL.
    Uses Apify's contact-info-scraper actor.
    """

    SOURCE_SLUG = "contact_scraper"
    SOURCE_NAME = "Contact Info Scraper"
    ACTOR_ID = "vdrmota/contact-info-scraper"
    DEFAULT_TIMEOUT_SECS = 180

    async def scrape_url(
        self,
        url: str,
        max_depth: int = 1,
    ) -> Dict[str, Any]:
        """
        Scrape contact info from a single URL.
        """
        run_input = {
            "startUrls": [{"url": url}],
            "maxRequestsPerCrawl": 3,
            "maxCrawlingDepth": max_depth,
        }

        items = await self.run_actor(run_input)

        if not items:
            return {}

        # Merge all results
        result = {
            'emails': [],
            'phones': [],
            'socials': {},
        }

        for item in items:
            result['emails'].extend(item.get('emails', []))
            result['phones'].extend(item.get('phoneNumbers', []))

            for key in ['linkedin', 'facebook', 'twitter', 'instagram']:
                if item.get(key) and key not in result['socials']:
                    result['socials'][key] = item[key]

        result['emails'] = list(set(result['emails']))
        result['phones'] = list(set(result['phones']))

        return result

    async def search_companies(self, *args, **kwargs):
        raise NotImplementedError()
