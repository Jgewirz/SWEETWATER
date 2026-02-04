"""
Intent Detector - Unified intent signal detection.

Combines:
- Hiring signals (job postings)
- News signals (funding, expansion, launches)
- Technology signals (tech stack analysis)

Into a single intent score for prioritizing leads.
"""
import asyncio
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from datetime import datetime
from enum import Enum
import logging

from .job_scraper import JobBoardScraper, HiringSignal
from .news_scraper import NewsScraper, NewsSignal
from .tech_detector import TechStackDetector, TechStackSignal

logger = logging.getLogger(__name__)


class IntentLevel(Enum):
    """Intent level classification."""
    HOT = "hot"           # Score 80-100: High priority, reach out NOW
    WARM = "warm"         # Score 50-79: Good opportunity, prioritize
    LUKEWARM = "lukewarm" # Score 25-49: Worth pursuing
    COLD = "cold"         # Score 0-24: Low priority


@dataclass
class IntentSignal:
    """A single intent signal detected."""
    signal_type: str      # hiring, funding, expansion, tech_stack, etc.
    source: str           # indeed, google_news, website, etc.
    strength: int         # 0-100
    description: str      # Human-readable description
    data: Dict[str, Any] = field(default_factory=dict)
    detected_at: datetime = field(default_factory=datetime.now)


@dataclass
class CompanyIntent:
    """Complete intent profile for a company."""
    company_name: str
    company_domain: Optional[str] = None

    # Individual signals
    hiring_signal: Optional[HiringSignal] = None
    news_signal: Optional[NewsSignal] = None
    tech_signal: Optional[TechStackSignal] = None

    # Aggregated signals
    signals: List[IntentSignal] = field(default_factory=list)

    # Scoring
    intent_score: int = 0
    intent_level: IntentLevel = IntentLevel.COLD

    # Insights
    primary_opportunity: Optional[str] = None
    messaging_angles: List[str] = field(default_factory=list)
    urgency_indicators: List[str] = field(default_factory=list)

    detected_at: datetime = field(default_factory=datetime.now)


class IntentDetector:
    """
    Unified intent detection across multiple signal sources.
    """

    def __init__(
        self,
        enable_hiring: bool = True,
        enable_news: bool = True,
        enable_tech: bool = True,
    ):
        self.enable_hiring = enable_hiring
        self.enable_news = enable_news
        self.enable_tech = enable_tech

        # Initialize scrapers
        self.job_scraper = JobBoardScraper() if enable_hiring else None
        self.news_scraper = NewsScraper() if enable_news else None
        self.tech_detector = TechStackDetector() if enable_tech else None

    async def detect(
        self,
        company_name: str,
        company_domain: Optional[str] = None,
        location: Optional[str] = None,
    ) -> CompanyIntent:
        """
        Detect all intent signals for a company.
        """
        intent = CompanyIntent(
            company_name=company_name,
            company_domain=company_domain,
        )

        # Gather signals concurrently
        tasks = []

        if self.enable_hiring and self.job_scraper:
            tasks.append(self._get_hiring_signal(company_name, company_domain, location))
        else:
            tasks.append(asyncio.coroutine(lambda: None)())

        if self.enable_news and self.news_scraper:
            tasks.append(self._get_news_signal(company_name, company_domain))
        else:
            tasks.append(asyncio.coroutine(lambda: None)())

        if self.enable_tech and self.tech_detector and company_domain:
            tasks.append(self._get_tech_signal(company_domain))
        else:
            tasks.append(asyncio.coroutine(lambda: None)())

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Process results
        if results[0] and not isinstance(results[0], Exception):
            intent.hiring_signal = results[0]
            intent.signals.extend(self._extract_hiring_signals(results[0]))

        if results[1] and not isinstance(results[1], Exception):
            intent.news_signal = results[1]
            intent.signals.extend(self._extract_news_signals(results[1]))

        if results[2] and not isinstance(results[2], Exception):
            intent.tech_signal = results[2]
            intent.signals.extend(self._extract_tech_signals(results[2]))

        # Calculate overall score
        intent.intent_score = self._calculate_intent_score(intent)
        intent.intent_level = self._classify_intent_level(intent.intent_score)

        # Generate insights
        self._generate_insights(intent)

        return intent

    async def _get_hiring_signal(
        self,
        company_name: str,
        company_domain: Optional[str],
        location: Optional[str]
    ) -> Optional[HiringSignal]:
        """Get hiring signal."""
        try:
            return await self.job_scraper.get_hiring_signal(
                company_name=company_name,
                company_domain=company_domain,
                location=location,
            )
        except Exception as e:
            logger.error(f"Hiring signal error: {e}")
            return None

    async def _get_news_signal(
        self,
        company_name: str,
        company_domain: Optional[str]
    ) -> Optional[NewsSignal]:
        """Get news signal."""
        try:
            return await self.news_scraper.get_news_signal(
                company_name=company_name,
                company_domain=company_domain,
            )
        except Exception as e:
            logger.error(f"News signal error: {e}")
            return None

    async def _get_tech_signal(self, domain: str) -> Optional[TechStackSignal]:
        """Get tech stack signal."""
        try:
            return await self.tech_detector.detect_from_website(domain)
        except Exception as e:
            logger.error(f"Tech signal error: {e}")
            return None

    def _extract_hiring_signals(self, hiring: HiringSignal) -> List[IntentSignal]:
        """Extract individual signals from hiring data."""
        signals = []

        if hiring.total_jobs > 0:
            signals.append(IntentSignal(
                signal_type='hiring_active',
                source='job_boards',
                strength=hiring.signal_strength,
                description=f"Actively hiring: {hiring.total_jobs} open positions",
                data={
                    'job_count': hiring.total_jobs,
                    'velocity': hiring.hiring_velocity,
                    'departments': hiring.departments_hiring,
                }
            ))

        # Specific department signals
        if 'marketing' in hiring.departments_hiring:
            signals.append(IntentSignal(
                signal_type='hiring_marketing',
                source='job_boards',
                strength=30,
                description="Hiring marketing roles - growth focus",
            ))

        if 'sales' in hiring.departments_hiring:
            signals.append(IntentSignal(
                signal_type='hiring_sales',
                source='job_boards',
                strength=25,
                description="Hiring sales roles - revenue expansion",
            ))

        # Leadership hiring
        if 'executive' in hiring.seniority_levels or 'senior_leadership' in hiring.seniority_levels:
            signals.append(IntentSignal(
                signal_type='hiring_leadership',
                source='job_boards',
                strength=35,
                description="Hiring leadership - major growth phase",
            ))

        return signals

    def _extract_news_signals(self, news: NewsSignal) -> List[IntentSignal]:
        """Extract individual signals from news data."""
        signals = []

        # Funding signal
        if news.funding_rounds:
            latest = news.funding_rounds[0]
            signals.append(IntentSignal(
                signal_type='funding_raised',
                source='news',
                strength=50,
                description=f"Recent funding: {latest.amount or 'undisclosed'}",
                data={
                    'amount': latest.amount,
                    'round_type': latest.round_type,
                }
            ))

        # Signal type specific
        for signal_type in news.signal_types:
            if signal_type == 'expansion':
                signals.append(IntentSignal(
                    signal_type='expanding',
                    source='news',
                    strength=25,
                    description="Company expansion mentioned in news",
                ))
            elif signal_type == 'product_launch':
                signals.append(IntentSignal(
                    signal_type='launching_product',
                    source='news',
                    strength=20,
                    description="New product/feature launch",
                ))
            elif signal_type == 'acquisition':
                signals.append(IntentSignal(
                    signal_type='acquisition_activity',
                    source='news',
                    strength=40,
                    description="Acquisition activity detected",
                ))

        # News volume
        if len(news.articles) >= 5:
            signals.append(IntentSignal(
                signal_type='high_news_volume',
                source='news',
                strength=15,
                description=f"Active in news: {len(news.articles)} recent articles",
            ))

        return signals

    def _extract_tech_signals(self, tech: TechStackSignal) -> List[IntentSignal]:
        """Extract individual signals from tech stack."""
        signals = []

        # Marketing automation
        if tech.has_marketing_automation:
            signals.append(IntentSignal(
                signal_type='has_marketing_automation',
                source='website',
                strength=15,
                description="Uses marketing automation tools",
                data={'tools': tech.categories.get('marketing_automation', [])}
            ))
        else:
            signals.append(IntentSignal(
                signal_type='no_marketing_automation',
                source='website',
                strength=25,
                description="No marketing automation detected - opportunity",
            ))

        # CRM
        if tech.has_crm:
            signals.append(IntentSignal(
                signal_type='has_crm',
                source='website',
                strength=10,
                description="Uses CRM system",
                data={'tools': tech.categories.get('crm', [])}
            ))

        # Ecommerce
        if tech.has_ecommerce:
            signals.append(IntentSignal(
                signal_type='ecommerce_business',
                source='website',
                strength=20,
                description="Ecommerce business detected",
                data={'platform': tech.categories.get('ecommerce', [])}
            ))

        return signals

    def _calculate_intent_score(self, intent: CompanyIntent) -> int:
        """Calculate overall intent score (0-100)."""
        score = 0

        # Hiring signal (0-35 points)
        if intent.hiring_signal:
            # Base score from hiring
            hiring_score = min(intent.hiring_signal.signal_strength * 0.35, 35)
            score += hiring_score

        # News signal (0-40 points)
        if intent.news_signal:
            # Funding is huge signal
            if intent.news_signal.funding_rounds:
                score += 25
            # Other news signals
            news_score = min(intent.news_signal.signal_strength * 0.25, 15)
            score += news_score

        # Tech signal (0-25 points)
        if intent.tech_signal:
            tech_score = min(intent.tech_signal.signal_strength * 0.25, 25)
            score += tech_score

        # Bonus for multiple strong signals
        strong_signals = sum(1 for s in intent.signals if s.strength >= 30)
        if strong_signals >= 3:
            score += 10
        elif strong_signals >= 2:
            score += 5

        return min(int(score), 100)

    def _classify_intent_level(self, score: int) -> IntentLevel:
        """Classify intent level from score."""
        if score >= 80:
            return IntentLevel.HOT
        elif score >= 50:
            return IntentLevel.WARM
        elif score >= 25:
            return IntentLevel.LUKEWARM
        else:
            return IntentLevel.COLD

    def _generate_insights(self, intent: CompanyIntent) -> None:
        """Generate actionable insights from signals."""

        # Determine primary opportunity
        signal_types = [s.signal_type for s in intent.signals]

        if 'funding_raised' in signal_types:
            intent.primary_opportunity = "Recently funded - has budget to spend"
            intent.urgency_indicators.append("Post-funding buying window")
            intent.messaging_angles.append("Help deploy new capital effectively")

        elif 'hiring_leadership' in signal_types:
            intent.primary_opportunity = "Leadership hiring - major changes coming"
            intent.urgency_indicators.append("New leaders make quick decisions")
            intent.messaging_angles.append("Support new leadership initiatives")

        elif 'hiring_marketing' in signal_types:
            intent.primary_opportunity = "Building marketing team - needs tools"
            intent.messaging_angles.append("Scale marketing efforts faster")

        elif 'no_marketing_automation' in signal_types:
            intent.primary_opportunity = "No automation - efficiency opportunity"
            intent.messaging_angles.append("Automate manual marketing tasks")

        elif 'ecommerce_business' in signal_types:
            intent.primary_opportunity = "Ecommerce growth opportunity"
            intent.messaging_angles.append("Grow online sales and revenue")

        elif 'hiring_active' in signal_types:
            intent.primary_opportunity = "Active hiring - company growing"
            intent.messaging_angles.append("Support your growth trajectory")

        # Add urgency indicators
        if intent.intent_level == IntentLevel.HOT:
            intent.urgency_indicators.append("High priority - reach out immediately")

        if intent.hiring_signal and intent.hiring_signal.hiring_velocity == 'aggressive':
            intent.urgency_indicators.append("Aggressive hiring pace")


async def detect_intent_batch(
    companies: List[Dict[str, str]],
    min_score: int = 0,
    concurrency: int = 3,
    enable_hiring: bool = True,
    enable_news: bool = True,
    enable_tech: bool = True,
) -> List[CompanyIntent]:
    """
    Batch detect intent for multiple companies.

    Args:
        companies: List of dicts with 'name' and optional 'domain', 'location'
        min_score: Minimum intent score to include in results
        concurrency: Number of concurrent detections
        enable_*: Enable/disable specific signal types

    Returns:
        List of CompanyIntent objects, sorted by score descending
    """
    detector = IntentDetector(
        enable_hiring=enable_hiring,
        enable_news=enable_news,
        enable_tech=enable_tech,
    )

    semaphore = asyncio.Semaphore(concurrency)
    results = []

    async def process_company(company: Dict[str, str]) -> Optional[CompanyIntent]:
        async with semaphore:
            try:
                intent = await detector.detect(
                    company_name=company['name'],
                    company_domain=company.get('domain'),
                    location=company.get('location'),
                )
                if intent.intent_score >= min_score:
                    return intent
            except Exception as e:
                logger.error(f"Error detecting intent for {company['name']}: {e}")
            return None

    tasks = [process_company(c) for c in companies]
    intents = await asyncio.gather(*tasks)

    # Filter and sort by score
    results = [i for i in intents if i is not None]
    results.sort(key=lambda x: x.intent_score, reverse=True)

    return results
