"""
Yelp Collector - Scrapes Yelp business listings via Apify
Good for local services with reviews and ratings
"""
from typing import Optional, List, Dict, Any
from urllib.parse import urlparse

from .apify_base import ApifyCollector
from .base import CollectedCompany


class YelpCollector(ApifyCollector):
    """Collects business data from Yelp via Apify"""

    SOURCE_SLUG = "yelp"
    SOURCE_NAME = "Yelp"
    ACTOR_ID = "jupri/yelp-scraper"
    DEFAULT_TIMEOUT_SECS = 600

    async def search_companies(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        **kwargs,
    ) -> List[CollectedCompany]:
        """
        Search Yelp for businesses.

        Args:
            query: Search term (e.g., "restaurants", "plumbers")
            location: Location to search (e.g., "New York, NY")
            max_results: Maximum results to return
        """
        # Build Yelp search URL
        search_url = f"https://www.yelp.com/search?find_desc={query}"
        if location:
            search_url += f"&find_loc={location.replace(' ', '+')}"

        run_input = {
            "startUrls": [{"url": search_url}],
            "maxItems": max_results,
            "scrapeReviews": False,  # Faster without reviews
            "reviewsLimit": 0,
        }

        # Add any extra kwargs
        run_input.update(kwargs.get("actor_input", {}))

        items = await self.run_actor(run_input)

        companies = []
        for item in items[:max_results]:
            company = self._parse_item(item)
            if company:
                companies.append(company)

        return companies

    def _parse_item(self, item: Dict[str, Any]) -> Optional[CollectedCompany]:
        """Parse Yelp result into CollectedCompany"""
        name = item.get("name") or item.get("title")
        if not name:
            return None

        # Address components
        address = item.get("address") or item.get("streetAddress")
        city = item.get("city")
        state = item.get("state")
        postal_code = item.get("zipCode") or item.get("postalCode")
        country = item.get("country", "USA")

        # If we have a full address string
        full_address = item.get("fullAddress") or item.get("formattedAddress")
        if full_address and not city:
            parts = full_address.split(",")
            if len(parts) >= 2:
                address = parts[0].strip()
                if len(parts) >= 3:
                    city = parts[-2].strip()
                    state_zip = parts[-1].strip().split()
                    if state_zip:
                        state = state_zip[0]
                        postal_code = state_zip[1] if len(state_zip) > 1 else None

        # Contact info
        phone = item.get("phone") or item.get("phoneNumber")
        website = item.get("website") or item.get("businessUrl")

        # Extract domain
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
        coordinates = item.get("coordinates") or {}
        latitude = coordinates.get("latitude") or item.get("latitude")
        longitude = coordinates.get("longitude") or item.get("longitude")

        # Category
        categories = item.get("categories") or []
        industry = None
        if categories:
            if isinstance(categories[0], dict):
                industry = categories[0].get("title") or categories[0].get("name")
            elif isinstance(categories[0], str):
                industry = categories[0]

        # Rating
        rating = item.get("rating")
        review_count = item.get("reviewCount") or item.get("numReviews")

        # Price level can indicate business type
        price = item.get("price")
        business_type = None
        if price:
            price_count = len(price) if isinstance(price, str) else price
            if price_count <= 1:
                business_type = "Budget"
            elif price_count == 2:
                business_type = "Moderate"
            elif price_count >= 3:
                business_type = "Upscale"

        company = CollectedCompany(
            name=name,
            source=self.SOURCE_SLUG,
            source_url=item.get("url") or item.get("businessUrl"),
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
            industry=industry,
            business_type=business_type,
            yelp_rating=rating,
            yelp_review_count=review_count,
            raw_data=item,
        )

        return company

    async def search_by_category(
        self,
        category: str,
        location: str,
        max_results: int = 100,
        **kwargs,
    ) -> List[CollectedCompany]:
        """
        Search Yelp by category.

        Args:
            category: Yelp category (e.g., "restaurants", "dentists")
            location: Location to search
            max_results: Maximum results
        """
        # Yelp category URL format
        search_url = f"https://www.yelp.com/search?cflt={category}&find_loc={location.replace(' ', '+')}"

        run_input = {
            "startUrls": [{"url": search_url}],
            "maxItems": max_results,
            "scrapeReviews": False,
        }

        items = await self.run_actor(run_input)

        companies = []
        for item in items[:max_results]:
            company = self._parse_item(item)
            if company:
                companies.append(company)

        return companies
