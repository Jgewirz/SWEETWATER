"""
Google Maps Collector - Scrapes Google Maps/Places via Apify
Primary source for local business leads
"""
from typing import Optional, List, Dict, Any
from urllib.parse import urlparse

from .apify_base import ApifyCollector
from .base import CollectedCompany, CollectedContact


class GoogleMapsCollector(ApifyCollector):
    """Collects business data from Google Maps via Apify"""

    SOURCE_SLUG = "google_maps"
    SOURCE_NAME = "Google Maps"
    ACTOR_ID = "compass/crawler-google-places"  # Updated to available actor
    DEFAULT_TIMEOUT_SECS = 600  # 10 minutes for large searches

    async def search_companies(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        language: str = "en",
        **kwargs,
    ) -> List[CollectedCompany]:
        """
        Search Google Maps for businesses.

        Args:
            query: Search term (e.g., "restaurants", "dental clinic")
            location: Location to search (e.g., "New York, NY")
            max_results: Maximum results to return
            language: Language code for results
        """
        # Build search query
        search_query = query
        if location:
            search_query = f"{query} in {location}"

        # Apify actor input for compass/crawler-google-places
        run_input = {
            "searchStringsArray": [search_query],
            "maxCrawledPlacesPerSearch": max_results,
            "language": language,
            "includeWebResults": False,
            "skipClosedPlaces": True,
            "scrapeDirectories": False,
        }

        # Add any extra kwargs
        run_input.update(kwargs.get("actor_input", {}))

        # Run actor
        items = await self.run_actor(run_input)

        # Parse results
        companies = []
        for item in items[:max_results]:
            company = self._parse_item(item)
            if company:
                companies.append(company)

        return companies

    def _parse_item(self, item: Dict[str, Any]) -> Optional[CollectedCompany]:
        """Parse Google Maps result into CollectedCompany"""
        name = item.get("title") or item.get("name")
        if not name:
            return None

        # Extract location components
        address = item.get("address") or item.get("street")
        city = item.get("city")
        state = item.get("state")
        postal_code = item.get("postalCode") or item.get("zipCode")
        country = item.get("countryCode", "USA")

        # If address is full, try to parse it
        if address and not city:
            # Address might be like "123 Main St, New York, NY 10001"
            parts = address.split(",")
            if len(parts) >= 3:
                address = parts[0].strip()
                city = parts[1].strip() if len(parts) > 1 else None
                state_zip = parts[2].strip() if len(parts) > 2 else ""
                state_parts = state_zip.split()
                if state_parts:
                    state = state_parts[0]
                    postal_code = state_parts[1] if len(state_parts) > 1 else None

        # Extract contact info
        phone = item.get("phone") or item.get("phoneUnformatted")
        website = item.get("website") or item.get("url")
        email = None

        # Check for emails in various fields
        emails = item.get("emails") or []
        if isinstance(emails, list) and emails:
            email = emails[0]
        elif item.get("email"):
            email = item.get("email")

        # Extract domain from website
        domain = None
        if website:
            try:
                parsed = urlparse(website if "://" in website else f"https://{website}")
                domain = parsed.netloc.lower()
                if domain.startswith("www."):
                    domain = domain[4:]
            except Exception:
                pass

        # Coordinates
        location = item.get("location") or {}
        latitude = location.get("lat") or item.get("latitude")
        longitude = location.get("lng") or item.get("longitude")

        # Social links
        social = item.get("socialProfiles") or {}
        linkedin_url = social.get("linkedin")
        facebook_url = social.get("facebook") or item.get("facebookUrl")
        twitter_url = social.get("twitter")
        instagram_url = social.get("instagram") or item.get("instagramUrl")

        # Category/Industry
        category = item.get("categoryName") or item.get("category")
        categories = item.get("categories") or []
        if categories and not category:
            category = categories[0] if isinstance(categories[0], str) else None

        company = CollectedCompany(
            name=name,
            source=self.SOURCE_SLUG,
            source_url=item.get("url") or item.get("placeUrl"),
            address=address,
            city=city,
            state=state,
            country=country,
            postal_code=postal_code,
            latitude=latitude,
            longitude=longitude,
            domain=domain,
            website=website,
            phone=phone,
            email=email,
            industry=category,
            google_rating=item.get("totalScore") or item.get("rating"),
            google_review_count=item.get("reviewsCount"),
            linkedin_url=linkedin_url,
            facebook_url=facebook_url,
            twitter_url=twitter_url,
            instagram_url=instagram_url,
            raw_data=item,
        )

        return company

    async def search_by_coordinates(
        self,
        query: str,
        latitude: float,
        longitude: float,
        zoom: int = 15,
        max_results: int = 100,
        **kwargs,
    ) -> List[CollectedCompany]:
        """
        Search Google Maps by coordinates.

        Args:
            query: Search term
            latitude: Center latitude
            longitude: Center longitude
            zoom: Map zoom level (higher = smaller area)
            max_results: Maximum results
        """
        run_input = {
            "searchStringsArray": [query],
            "lat": str(latitude),
            "lng": str(longitude),
            "zoom": zoom,
            "maxCrawledPlacesPerSearch": max_results,
            "scrapeContacts": True,
            "scrapeEmails": True,
        }

        items = await self.run_actor(run_input)

        companies = []
        for item in items[:max_results]:
            company = self._parse_item(item)
            if company:
                companies.append(company)

        return companies
