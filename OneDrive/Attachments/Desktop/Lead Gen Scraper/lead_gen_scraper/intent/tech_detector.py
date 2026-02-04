"""
Technology Stack Detector - Detects what technologies a company uses.

Use cases:
- Find companies using competitor products (replacement opportunity)
- Find companies using complementary products (integration opportunity)
- Find companies with specific tech needs (service opportunity)
"""
import asyncio
import httpx
import re
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Set
from bs4 import BeautifulSoup
import logging

logger = logging.getLogger(__name__)


@dataclass
class TechSignature:
    """A detected technology on a website."""
    name: str
    category: str  # analytics, marketing, crm, ecommerce, etc.
    confidence: float  # 0-1
    detection_method: str  # html, script, header, meta


@dataclass
class TechStackSignal:
    """Technology stack signal for a company."""
    company_domain: str
    technologies: List[TechSignature] = field(default_factory=list)
    categories: Dict[str, List[str]] = field(default_factory=dict)
    signal_strength: int = 0
    has_marketing_automation: bool = False
    has_crm: bool = False
    has_analytics: bool = False
    has_ecommerce: bool = False


# Technology detection signatures
TECH_SIGNATURES = {
    # Analytics
    'google_analytics': {
        'category': 'analytics',
        'patterns': [
            r'google-analytics\.com',
            r'googletagmanager\.com',
            r'gtag\(',
            r'ga\(',
            r'UA-\d+-\d+',
            r'G-[A-Z0-9]+',
        ]
    },
    'hotjar': {
        'category': 'analytics',
        'patterns': [
            r'hotjar\.com',
            r'static\.hotjar\.com',
            r'hj\(',
        ]
    },
    'mixpanel': {
        'category': 'analytics',
        'patterns': [
            r'mixpanel\.com',
            r'cdn\.mxpnl\.com',
            r'mixpanel\.',
        ]
    },
    'segment': {
        'category': 'analytics',
        'patterns': [
            r'segment\.com',
            r'cdn\.segment\.com',
            r'analytics\.load',
        ]
    },
    'amplitude': {
        'category': 'analytics',
        'patterns': [
            r'amplitude\.com',
            r'cdn\.amplitude\.com',
        ]
    },

    # Marketing Automation
    'hubspot': {
        'category': 'marketing_automation',
        'patterns': [
            r'hubspot\.com',
            r'js\.hs-scripts\.com',
            r'hbspt\.',
            r'hs-analytics',
            r'hubspot-forms',
        ]
    },
    'marketo': {
        'category': 'marketing_automation',
        'patterns': [
            r'marketo\.com',
            r'munchkin\.marketo\.net',
            r'mktoForms',
        ]
    },
    'mailchimp': {
        'category': 'marketing_automation',
        'patterns': [
            r'mailchimp\.com',
            r'chimpstatic\.com',
            r'mc\.us\d+\.list-manage\.com',
        ]
    },
    'klaviyo': {
        'category': 'marketing_automation',
        'patterns': [
            r'klaviyo\.com',
            r'static\.klaviyo\.com',
            r'_learnq',
        ]
    },
    'activecampaign': {
        'category': 'marketing_automation',
        'patterns': [
            r'activecampaign\.com',
            r'activehosted\.com',
        ]
    },
    'intercom': {
        'category': 'marketing_automation',
        'patterns': [
            r'intercom\.com',
            r'widget\.intercom\.io',
            r'Intercom\(',
        ]
    },
    'drift': {
        'category': 'marketing_automation',
        'patterns': [
            r'drift\.com',
            r'js\.driftt\.com',
        ]
    },

    # CRM
    'salesforce': {
        'category': 'crm',
        'patterns': [
            r'salesforce\.com',
            r'force\.com',
            r'pardot\.com',
        ]
    },
    'pipedrive': {
        'category': 'crm',
        'patterns': [
            r'pipedrive\.com',
        ]
    },
    'zoho': {
        'category': 'crm',
        'patterns': [
            r'zoho\.com',
            r'zohocdn\.com',
        ]
    },

    # Ecommerce
    'shopify': {
        'category': 'ecommerce',
        'patterns': [
            r'shopify\.com',
            r'cdn\.shopify\.com',
            r'myshopify\.com',
            r'Shopify\.',
        ]
    },
    'woocommerce': {
        'category': 'ecommerce',
        'patterns': [
            r'woocommerce',
            r'wc-ajax',
            r'add-to-cart',
        ]
    },
    'bigcommerce': {
        'category': 'ecommerce',
        'patterns': [
            r'bigcommerce\.com',
            r'bigcommerce-v1',
        ]
    },
    'magento': {
        'category': 'ecommerce',
        'patterns': [
            r'magento',
            r'mage/',
            r'Magento_',
        ]
    },

    # Advertising
    'google_ads': {
        'category': 'advertising',
        'patterns': [
            r'googleadservices\.com',
            r'googlesyndication\.com',
            r'googleads\.g\.doubleclick\.net',
            r'AW-\d+',
        ]
    },
    'facebook_pixel': {
        'category': 'advertising',
        'patterns': [
            r'connect\.facebook\.net',
            r'fbq\(',
            r'facebook\.com/tr',
        ]
    },
    'linkedin_insight': {
        'category': 'advertising',
        'patterns': [
            r'snap\.licdn\.com',
            r'linkedin\.com/insight',
            r'_linkedin_data_partner_ids',
        ]
    },

    # Live Chat
    'zendesk': {
        'category': 'support',
        'patterns': [
            r'zendesk\.com',
            r'zopim\.com',
            r'zdassets\.com',
        ]
    },
    'freshdesk': {
        'category': 'support',
        'patterns': [
            r'freshdesk\.com',
            r'freshchat\.com',
        ]
    },
    'crisp': {
        'category': 'support',
        'patterns': [
            r'crisp\.chat',
            r'client\.crisp\.chat',
        ]
    },

    # CMS
    'wordpress': {
        'category': 'cms',
        'patterns': [
            r'wp-content',
            r'wp-includes',
            r'wp-json',
            r'wordpress',
        ]
    },
    'webflow': {
        'category': 'cms',
        'patterns': [
            r'webflow\.com',
            r'assets\.website-files\.com',
        ]
    },
    'squarespace': {
        'category': 'cms',
        'patterns': [
            r'squarespace\.com',
            r'static1\.squarespace\.com',
        ]
    },
    'wix': {
        'category': 'cms',
        'patterns': [
            r'wix\.com',
            r'static\.wixstatic\.com',
            r'wixsite\.com',
        ]
    },
}


class TechStackDetector:
    """
    Detects technology stack from a company's website.
    """

    def __init__(self):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        }
        # Compile patterns for efficiency
        self._compiled_patterns = {}
        for tech, config in TECH_SIGNATURES.items():
            self._compiled_patterns[tech] = [
                re.compile(p, re.IGNORECASE)
                for p in config['patterns']
            ]

    async def detect_from_website(
        self,
        domain: str,
        timeout: float = 30.0
    ) -> TechStackSignal:
        """
        Detect technologies from a website's homepage.
        """
        detected: List[TechSignature] = []
        url = f"https://{domain}"

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(
                    url,
                    headers=self.headers,
                    follow_redirects=True
                )

                if response.status_code == 200:
                    html = response.text
                    headers = response.headers

                    # Detect from HTML
                    detected.extend(self._detect_from_html(html))

                    # Detect from headers
                    detected.extend(self._detect_from_headers(headers))

        except Exception as e:
            logger.debug(f"Error fetching {domain}: {e}")

        # Build signal
        categories: Dict[str, List[str]] = {}
        for tech in detected:
            if tech.category not in categories:
                categories[tech.category] = []
            if tech.name not in categories[tech.category]:
                categories[tech.category].append(tech.name)

        signal = TechStackSignal(
            company_domain=domain,
            technologies=detected,
            categories=categories,
            has_marketing_automation='marketing_automation' in categories,
            has_crm='crm' in categories,
            has_analytics='analytics' in categories,
            has_ecommerce='ecommerce' in categories,
        )

        signal.signal_strength = self._calculate_signal_strength(signal)

        return signal

    def _detect_from_html(self, html: str) -> List[TechSignature]:
        """Detect technologies from HTML content."""
        detected = []

        for tech_name, patterns in self._compiled_patterns.items():
            for pattern in patterns:
                if pattern.search(html):
                    detected.append(TechSignature(
                        name=tech_name,
                        category=TECH_SIGNATURES[tech_name]['category'],
                        confidence=0.9,
                        detection_method='html',
                    ))
                    break  # Found this tech, move to next

        return detected

    def _detect_from_headers(self, headers: httpx.Headers) -> List[TechSignature]:
        """Detect technologies from HTTP headers."""
        detected = []

        # Server header
        server = headers.get('server', '').lower()
        if 'nginx' in server:
            detected.append(TechSignature(
                name='nginx',
                category='infrastructure',
                confidence=1.0,
                detection_method='header',
            ))
        elif 'apache' in server:
            detected.append(TechSignature(
                name='apache',
                category='infrastructure',
                confidence=1.0,
                detection_method='header',
            ))

        # X-Powered-By
        powered_by = headers.get('x-powered-by', '').lower()
        if 'php' in powered_by:
            detected.append(TechSignature(
                name='php',
                category='infrastructure',
                confidence=1.0,
                detection_method='header',
            ))
        if 'express' in powered_by:
            detected.append(TechSignature(
                name='express',
                category='infrastructure',
                confidence=1.0,
                detection_method='header',
            ))

        return detected

    def _calculate_signal_strength(self, signal: TechStackSignal) -> int:
        """Calculate technology signal strength (0-100)."""
        score = 0

        # Marketing automation = high value
        if signal.has_marketing_automation:
            score += 30

        # CRM = high value
        if signal.has_crm:
            score += 25

        # Analytics = using data
        if signal.has_analytics:
            score += 15

        # Ecommerce = transactional
        if signal.has_ecommerce:
            score += 15

        # Tech diversity bonus
        tech_count = len(signal.technologies)
        score += min(tech_count * 3, 15)

        return min(score, 100)

    def get_targeting_insights(self, signal: TechStackSignal) -> Dict:
        """
        Get actionable insights from tech stack for targeting.
        """
        insights = {
            'opportunity_type': [],
            'messaging_angles': [],
            'competitor_replacement': [],
            'integration_opportunity': [],
        }

        # Analyze for opportunities
        tech_names = [t.name for t in signal.technologies]

        # No marketing automation = opportunity
        if not signal.has_marketing_automation:
            insights['opportunity_type'].append('no_marketing_automation')
            insights['messaging_angles'].append('Help automate marketing workflows')

        # Basic tools = upgrade opportunity
        if 'mailchimp' in tech_names and 'hubspot' not in tech_names:
            insights['opportunity_type'].append('basic_to_advanced')
            insights['competitor_replacement'].append('mailchimp')
            insights['messaging_angles'].append('Scale beyond basic email marketing')

        # Multiple point solutions = consolidation opportunity
        categories_count = len(signal.categories)
        if categories_count >= 3:
            insights['opportunity_type'].append('consolidation')
            insights['messaging_angles'].append('Consolidate your marketing stack')

        # Ecommerce without advanced marketing
        if signal.has_ecommerce and not signal.has_marketing_automation:
            insights['opportunity_type'].append('ecommerce_growth')
            insights['messaging_angles'].append('Grow your store with automation')

        # Integration opportunities
        if 'shopify' in tech_names:
            insights['integration_opportunity'].append('shopify_integration')
        if 'hubspot' in tech_names:
            insights['integration_opportunity'].append('hubspot_integration')
        if 'salesforce' in tech_names:
            insights['integration_opportunity'].append('salesforce_integration')

        return insights


async def analyze_tech_stacks(
    domains: List[str],
    concurrency: int = 5
) -> List[TechStackSignal]:
    """
    Batch analyze tech stacks for multiple domains.
    """
    detector = TechStackDetector()
    semaphore = asyncio.Semaphore(concurrency)

    async def process_domain(domain: str) -> Optional[TechStackSignal]:
        async with semaphore:
            try:
                return await detector.detect_from_website(domain)
            except Exception as e:
                logger.error(f"Error analyzing {domain}: {e}")
                return None

    tasks = [process_domain(d) for d in domains]
    results = await asyncio.gather(*tasks)

    return [r for r in results if r is not None]
