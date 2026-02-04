"""
News & Funding Scraper - Detects growth signals from news.

Signals:
- Recent funding rounds
- Acquisitions
- New product launches
- Leadership changes
- Office expansions
- Awards/recognition
"""
import asyncio
import httpx
import re
from dataclasses import dataclass, field
from typing import List, Optional, Dict
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
import logging

logger = logging.getLogger(__name__)


@dataclass
class NewsArticle:
    """A news article about a company."""
    title: str
    source: str
    url: str
    published_date: Optional[datetime] = None
    snippet: Optional[str] = None
    signal_type: Optional[str] = None  # funding, acquisition, launch, expansion, etc.


@dataclass
class FundingRound:
    """A funding round for a company."""
    company: str
    amount: Optional[str] = None
    round_type: Optional[str] = None  # seed, series_a, series_b, etc.
    date: Optional[datetime] = None
    investors: List[str] = field(default_factory=list)
    source_url: Optional[str] = None


@dataclass
class NewsSignal:
    """News-based intent signal for a company."""
    company_name: str
    company_domain: Optional[str] = None
    articles: List[NewsArticle] = field(default_factory=list)
    funding_rounds: List[FundingRound] = field(default_factory=list)
    signal_types: List[str] = field(default_factory=list)
    signal_strength: int = 0
    detected_at: datetime = field(default_factory=datetime.now)


# Keywords for detecting signal types
SIGNAL_KEYWORDS = {
    'funding': [
        'raises', 'raised', 'funding', 'investment', 'series a', 'series b',
        'series c', 'seed round', 'venture', 'million', 'billion', 'capital',
        'secures', 'closes', 'round', 'backed', 'investor', 'valuation'
    ],
    'acquisition': [
        'acquires', 'acquired', 'acquisition', 'merger', 'merges', 'buys',
        'bought', 'purchase', 'deal', 'takeover'
    ],
    'expansion': [
        'expands', 'expansion', 'opens', 'new office', 'new location',
        'headquarters', 'relocates', 'grows', 'growth', 'hires', 'hiring'
    ],
    'product_launch': [
        'launches', 'launch', 'announces', 'introduces', 'unveils', 'releases',
        'new product', 'new feature', 'new service', 'beta', 'rollout'
    ],
    'leadership': [
        'appoints', 'names', 'hires', 'joins', 'ceo', 'cto', 'cmo', 'cfo',
        'executive', 'chief', 'president', 'founder', 'leadership'
    ],
    'award': [
        'award', 'wins', 'winner', 'recognized', 'named', 'best', 'top',
        'inc 5000', 'forbes', 'fastest growing', 'innovation'
    ],
    'partnership': [
        'partners', 'partnership', 'collaboration', 'alliance', 'integrates',
        'integration', 'teams up', 'joins forces'
    ]
}


class NewsScraper:
    """
    Scrapes news sources for company growth signals.
    """

    def __init__(self):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        }

    async def search_google_news(
        self,
        company_name: str,
        days_back: int = 90,
        max_results: int = 20
    ) -> List[NewsArticle]:
        """
        Search Google News for recent articles about a company.
        """
        articles = []

        # Build search query with date filter
        query = f'"{company_name}" (funding OR growth OR expansion OR launches OR acquired)'
        date_filter = f'&tbs=qdr:d{days_back}'  # Last N days

        search_url = f"https://www.google.com/search?q={query.replace(' ', '+')}&tbm=nws{date_filter}"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    search_url,
                    headers=self.headers,
                    follow_redirects=True
                )

                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, 'html.parser')

                    # Find news results
                    news_items = soup.find_all('div', class_=re.compile(r'result|news|article'))

                    for item in news_items[:max_results]:
                        title_elem = item.find(['h3', 'h4', 'a'])
                        if title_elem:
                            title = title_elem.get_text(strip=True)

                            # Extract source
                            source_elem = item.find(['span', 'cite'], class_=re.compile(r'source|site'))
                            source = source_elem.get_text(strip=True) if source_elem else 'Unknown'

                            # Extract snippet
                            snippet_elem = item.find(['div', 'span'], class_=re.compile(r'snippet|desc|text'))
                            snippet = snippet_elem.get_text(strip=True) if snippet_elem else None

                            # Detect signal type from content
                            signal_type = self._detect_signal_type(title + ' ' + (snippet or ''))

                            articles.append(NewsArticle(
                                title=title,
                                source=source,
                                url=search_url,
                                snippet=snippet,
                                signal_type=signal_type,
                            ))

        except Exception as e:
            logger.error(f"Google News search error: {e}")

        return articles

    async def search_bing_news(
        self,
        company_name: str,
        days_back: int = 90,
        max_results: int = 20
    ) -> List[NewsArticle]:
        """
        Search Bing News as a backup source.
        """
        articles = []

        query = f'"{company_name}" funding OR growth OR expansion'
        search_url = f"https://www.bing.com/news/search?q={query.replace(' ', '+')}&qft=interval%3d%22{days_back}%22"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    search_url,
                    headers=self.headers,
                    follow_redirects=True
                )

                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, 'html.parser')

                    news_items = soup.find_all('div', class_=re.compile(r'news-card|news_card'))

                    for item in news_items[:max_results]:
                        title_elem = item.find(['a', 'h2', 'h3'])
                        if title_elem:
                            title = title_elem.get_text(strip=True)

                            link = title_elem.get('href', search_url)

                            source_elem = item.find(['span', 'cite'], class_=re.compile(r'source'))
                            source = source_elem.get_text(strip=True) if source_elem else 'Bing News'

                            signal_type = self._detect_signal_type(title)

                            articles.append(NewsArticle(
                                title=title,
                                source=source,
                                url=link if link.startswith('http') else search_url,
                                signal_type=signal_type,
                            ))

        except Exception as e:
            logger.error(f"Bing News search error: {e}")

        return articles

    async def check_crunchbase_funding(
        self,
        company_name: str
    ) -> List[FundingRound]:
        """
        Check Crunchbase for funding information (via Google).
        Note: Direct API requires paid subscription.
        """
        funding_rounds = []

        query = f'site:crunchbase.com "{company_name}" funding'
        search_url = f"https://www.google.com/search?q={query.replace(' ', '+')}"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    search_url,
                    headers=self.headers,
                    follow_redirects=True
                )

                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, 'html.parser')

                    # Look for funding mentions in snippets
                    snippets = soup.find_all(['span', 'div'], class_=re.compile(r'snippet|desc'))

                    for snippet in snippets:
                        text = snippet.get_text()

                        # Extract funding amounts
                        amount_match = re.search(
                            r'\$(\d+(?:\.\d+)?)\s*(million|billion|M|B|k)?',
                            text,
                            re.IGNORECASE
                        )

                        # Extract round type
                        round_match = re.search(
                            r'(seed|series\s*[a-e]|pre-seed|angel|bridge)',
                            text,
                            re.IGNORECASE
                        )

                        if amount_match or round_match:
                            funding_rounds.append(FundingRound(
                                company=company_name,
                                amount=amount_match.group(0) if amount_match else None,
                                round_type=round_match.group(0) if round_match else None,
                                source_url=search_url,
                            ))

        except Exception as e:
            logger.error(f"Crunchbase search error: {e}")

        return funding_rounds

    async def get_news_signal(
        self,
        company_name: str,
        company_domain: Optional[str] = None,
        days_back: int = 90
    ) -> NewsSignal:
        """
        Get comprehensive news signal for a company.
        """
        all_articles = []
        funding_rounds = []

        # Search multiple sources concurrently
        tasks = [
            self.search_google_news(company_name, days_back),
            self.search_bing_news(company_name, days_back),
            self.check_crunchbase_funding(company_name),
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        for i, result in enumerate(results):
            if isinstance(result, list):
                if i < 2:  # News articles
                    all_articles.extend(result)
                else:  # Funding rounds
                    funding_rounds.extend(result)

        # Deduplicate articles by title
        seen_titles = set()
        unique_articles = []
        for article in all_articles:
            title_key = article.title.lower()[:50]
            if title_key not in seen_titles:
                seen_titles.add(title_key)
                unique_articles.append(article)

        # Collect signal types
        signal_types = list(set(
            a.signal_type for a in unique_articles
            if a.signal_type
        ))

        # Calculate signal strength
        signal_strength = self._calculate_signal_strength(
            unique_articles,
            funding_rounds,
            signal_types
        )

        return NewsSignal(
            company_name=company_name,
            company_domain=company_domain,
            articles=unique_articles,
            funding_rounds=funding_rounds,
            signal_types=signal_types,
            signal_strength=signal_strength,
        )

    def _detect_signal_type(self, text: str) -> Optional[str]:
        """Detect the type of signal from text."""
        text_lower = text.lower()

        for signal_type, keywords in SIGNAL_KEYWORDS.items():
            if any(kw in text_lower for kw in keywords):
                return signal_type

        return None

    def _calculate_signal_strength(
        self,
        articles: List[NewsArticle],
        funding_rounds: List[FundingRound],
        signal_types: List[str]
    ) -> int:
        """Calculate news signal strength (0-100)."""
        score = 0

        # Recent funding is strongest signal
        if funding_rounds:
            score += 40
            # Bonus for larger rounds
            for fr in funding_rounds:
                if fr.amount and ('billion' in fr.amount.lower() or 'B' in fr.amount):
                    score += 20
                elif fr.amount and ('million' in fr.amount.lower() or 'M' in fr.amount):
                    score += 10

        # Article count
        article_count = len(articles)
        if article_count >= 10:
            score += 20
        elif article_count >= 5:
            score += 15
        elif article_count >= 3:
            score += 10
        elif article_count >= 1:
            score += 5

        # Signal type bonuses
        if 'funding' in signal_types:
            score += 15
        if 'acquisition' in signal_types:
            score += 15
        if 'expansion' in signal_types:
            score += 10
        if 'product_launch' in signal_types:
            score += 10
        if 'leadership' in signal_types:
            score += 5

        return min(score, 100)


async def find_companies_with_news(
    company_list: List[Dict[str, str]],
    min_signal_strength: int = 20,
    days_back: int = 90,
    concurrency: int = 3
) -> List[NewsSignal]:
    """
    Batch process companies to find those with recent news/funding.

    Args:
        company_list: List of dicts with 'name' and optional 'domain'
        min_signal_strength: Minimum signal strength to include
        days_back: How many days of news to search
        concurrency: Number of concurrent requests

    Returns:
        List of companies with news signals
    """
    scraper = NewsScraper()
    semaphore = asyncio.Semaphore(concurrency)
    results = []

    async def process_company(company: Dict[str, str]) -> Optional[NewsSignal]:
        async with semaphore:
            try:
                signal = await scraper.get_news_signal(
                    company_name=company['name'],
                    company_domain=company.get('domain'),
                    days_back=days_back,
                )
                if signal.signal_strength >= min_signal_strength:
                    return signal
            except Exception as e:
                logger.error(f"Error processing {company['name']}: {e}")
            return None

    tasks = [process_company(c) for c in company_list]
    signals = await asyncio.gather(*tasks)

    return [s for s in signals if s is not None]
