"""
Job Board Scraper - Detects hiring intent signals.

Companies that are hiring = growing = have budget = good leads.

Sources:
- Indeed
- LinkedIn Jobs (via Google)
- Glassdoor
- Company career pages
"""
import asyncio
import httpx
import re
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
import logging

logger = logging.getLogger(__name__)


@dataclass
class JobPosting:
    """A job posting found for a company."""
    title: str
    company: str
    location: str
    source: str
    url: str
    posted_date: Optional[datetime] = None
    salary_range: Optional[str] = None
    job_type: Optional[str] = None  # full-time, contract, etc.
    seniority: Optional[str] = None  # entry, mid, senior, executive
    department: Optional[str] = None  # marketing, sales, engineering


@dataclass
class HiringSignal:
    """Hiring intent signal for a company."""
    company_name: str
    company_domain: Optional[str] = None
    total_jobs: int = 0
    jobs: List[JobPosting] = field(default_factory=list)
    hiring_velocity: str = "unknown"  # low, medium, high, aggressive
    departments_hiring: List[str] = field(default_factory=list)
    seniority_levels: List[str] = field(default_factory=list)
    signal_strength: int = 0  # 0-100
    detected_at: datetime = field(default_factory=datetime.now)


# Keywords that indicate high-value hiring
GROWTH_ROLE_KEYWORDS = {
    'high_intent': [
        'head of', 'director', 'vp ', 'vice president', 'chief',
        'founder', 'partner', 'president', 'ceo', 'cmo', 'cto', 'cfo',
        'growth', 'revenue', 'demand gen', 'expansion'
    ],
    'medium_intent': [
        'manager', 'lead', 'senior', 'principal', 'architect',
        'strategist', 'team lead'
    ],
    'marketing_roles': [
        'marketing', 'brand', 'content', 'seo', 'ppc', 'social media',
        'digital marketing', 'growth marketing', 'product marketing',
        'email marketing', 'campaign', 'creative director'
    ],
    'sales_roles': [
        'sales', 'account executive', 'business development', 'bdr', 'sdr',
        'enterprise', 'partnerships', 'channel'
    ]
}


class JobBoardScraper:
    """
    Scrapes job boards to detect hiring intent.
    """

    def __init__(self, proxy_url: Optional[str] = None):
        self.proxy_url = proxy_url
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
        }

    async def search_google_jobs(
        self,
        company_name: str,
        location: Optional[str] = None,
        max_results: int = 20
    ) -> List[JobPosting]:
        """
        Search for jobs via Google (searches Indeed, LinkedIn, Glassdoor, etc.)
        """
        jobs = []

        # Build search query
        query = f'"{company_name}" jobs'
        if location:
            query += f' {location}'

        # Search Google for job listings
        search_url = f"https://www.google.com/search?q={query.replace(' ', '+')}&ibp=htl;jobs"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    search_url,
                    headers=self.headers,
                    follow_redirects=True
                )

                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, 'html.parser')

                    # Parse job listings from Google Jobs
                    job_cards = soup.find_all('div', class_=re.compile(r'job|listing|result'))

                    for card in job_cards[:max_results]:
                        title_elem = card.find(['h2', 'h3', 'a'], class_=re.compile(r'title|heading'))
                        if title_elem:
                            jobs.append(JobPosting(
                                title=title_elem.get_text(strip=True),
                                company=company_name,
                                location=location or 'Unknown',
                                source='google_jobs',
                                url=search_url,
                            ))

        except Exception as e:
            logger.error(f"Google Jobs search error: {e}")

        return jobs

    async def search_indeed(
        self,
        company_name: str,
        location: Optional[str] = "United States",
        max_results: int = 20
    ) -> List[JobPosting]:
        """
        Search Indeed for company job postings.
        """
        jobs = []

        # Indeed search URL
        query = company_name.replace(' ', '+')
        loc = (location or 'United States').replace(' ', '+')
        url = f"https://www.indeed.com/jobs?q={query}&l={loc}&sort=date"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    url,
                    headers=self.headers,
                    follow_redirects=True
                )

                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, 'html.parser')

                    # Find job cards
                    job_cards = soup.find_all('div', class_=re.compile(r'job_seen|jobsearch|result'))

                    for card in job_cards[:max_results]:
                        # Extract title
                        title_elem = card.find(['h2', 'a'], class_=re.compile(r'title|jobTitle'))
                        title = title_elem.get_text(strip=True) if title_elem else None

                        # Extract company
                        company_elem = card.find(['span', 'div'], class_=re.compile(r'company|companyName'))
                        found_company = company_elem.get_text(strip=True) if company_elem else company_name

                        # Only include if it matches our target company
                        if title and company_name.lower() in found_company.lower():
                            # Extract location
                            loc_elem = card.find(['div', 'span'], class_=re.compile(r'location|companyLocation'))
                            job_location = loc_elem.get_text(strip=True) if loc_elem else location

                            # Extract salary if available
                            salary_elem = card.find(['div', 'span'], class_=re.compile(r'salary|salaryText'))
                            salary = salary_elem.get_text(strip=True) if salary_elem else None

                            # Determine seniority
                            seniority = self._detect_seniority(title)
                            department = self._detect_department(title)

                            jobs.append(JobPosting(
                                title=title,
                                company=found_company,
                                location=job_location or 'Unknown',
                                source='indeed',
                                url=url,
                                salary_range=salary,
                                seniority=seniority,
                                department=department,
                            ))

        except Exception as e:
            logger.error(f"Indeed search error for {company_name}: {e}")

        return jobs

    async def scrape_careers_page(
        self,
        company_domain: str,
        max_results: int = 50
    ) -> List[JobPosting]:
        """
        Scrape the company's own careers/jobs page.
        """
        jobs = []

        # Common career page paths
        career_paths = [
            '/careers', '/jobs', '/careers/open-positions',
            '/about/careers', '/join-us', '/work-with-us',
            '/opportunities', '/hiring', '/job-openings',
            '/careers/jobs', '/company/careers', '/team/jobs'
        ]

        base_url = f"https://{company_domain}"

        async with httpx.AsyncClient(timeout=20.0) as client:
            for path in career_paths:
                try:
                    url = f"{base_url}{path}"
                    response = await client.get(
                        url,
                        headers=self.headers,
                        follow_redirects=True
                    )

                    if response.status_code == 200:
                        soup = BeautifulSoup(response.text, 'html.parser')

                        # Look for job listings
                        # Common patterns: job titles in h2/h3, links with job keywords
                        job_elements = soup.find_all(
                            ['h2', 'h3', 'h4', 'a', 'div', 'li'],
                            string=re.compile(
                                r'(manager|director|developer|engineer|designer|'
                                r'analyst|coordinator|specialist|executive|lead|'
                                r'marketing|sales|growth|senior|junior)',
                                re.IGNORECASE
                            )
                        )

                        for elem in job_elements[:max_results]:
                            title = elem.get_text(strip=True)
                            if len(title) > 5 and len(title) < 100:  # Reasonable title length
                                jobs.append(JobPosting(
                                    title=title,
                                    company=company_domain,
                                    location='Company Website',
                                    source='careers_page',
                                    url=url,
                                    seniority=self._detect_seniority(title),
                                    department=self._detect_department(title),
                                ))

                        if jobs:
                            break  # Found careers page, stop searching

                except Exception as e:
                    continue  # Try next path

        return jobs

    async def get_hiring_signal(
        self,
        company_name: str,
        company_domain: Optional[str] = None,
        location: Optional[str] = None
    ) -> HiringSignal:
        """
        Get comprehensive hiring signal for a company.
        Combines multiple sources to determine hiring intent.
        """
        all_jobs = []

        # Search multiple sources concurrently
        tasks = [
            self.search_indeed(company_name, location),
        ]

        if company_domain:
            tasks.append(self.scrape_careers_page(company_domain))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        for result in results:
            if isinstance(result, list):
                all_jobs.extend(result)

        # Deduplicate by title
        seen_titles = set()
        unique_jobs = []
        for job in all_jobs:
            title_key = job.title.lower().strip()
            if title_key not in seen_titles:
                seen_titles.add(title_key)
                unique_jobs.append(job)

        # Analyze hiring patterns
        departments = list(set(j.department for j in unique_jobs if j.department))
        seniorities = list(set(j.seniority for j in unique_jobs if j.seniority))

        # Calculate hiring velocity
        velocity = self._calculate_velocity(unique_jobs)

        # Calculate signal strength (0-100)
        signal_strength = self._calculate_signal_strength(unique_jobs, departments, seniorities)

        return HiringSignal(
            company_name=company_name,
            company_domain=company_domain,
            total_jobs=len(unique_jobs),
            jobs=unique_jobs,
            hiring_velocity=velocity,
            departments_hiring=departments,
            seniority_levels=seniorities,
            signal_strength=signal_strength,
        )

    def _detect_seniority(self, title: str) -> Optional[str]:
        """Detect seniority level from job title."""
        title_lower = title.lower()

        if any(k in title_lower for k in ['chief', 'ceo', 'cto', 'cmo', 'cfo', 'president', 'founder']):
            return 'executive'
        elif any(k in title_lower for k in ['vp', 'vice president', 'director', 'head of']):
            return 'senior_leadership'
        elif any(k in title_lower for k in ['senior', 'sr.', 'lead', 'principal', 'staff']):
            return 'senior'
        elif any(k in title_lower for k in ['manager', 'team lead']):
            return 'manager'
        elif any(k in title_lower for k in ['junior', 'jr.', 'associate', 'entry']):
            return 'junior'
        elif any(k in title_lower for k in ['intern', 'trainee', 'apprentice']):
            return 'intern'
        else:
            return 'mid'

    def _detect_department(self, title: str) -> Optional[str]:
        """Detect department from job title."""
        title_lower = title.lower()

        if any(k in title_lower for k in GROWTH_ROLE_KEYWORDS['marketing_roles']):
            return 'marketing'
        elif any(k in title_lower for k in GROWTH_ROLE_KEYWORDS['sales_roles']):
            return 'sales'
        elif any(k in title_lower for k in ['engineer', 'developer', 'devops', 'backend', 'frontend', 'full stack']):
            return 'engineering'
        elif any(k in title_lower for k in ['designer', 'ux', 'ui', 'creative', 'art director']):
            return 'design'
        elif any(k in title_lower for k in ['hr', 'human resources', 'people', 'talent', 'recruiting']):
            return 'hr'
        elif any(k in title_lower for k in ['finance', 'accounting', 'controller', 'bookkeeper']):
            return 'finance'
        elif any(k in title_lower for k in ['operations', 'ops', 'logistics', 'supply chain']):
            return 'operations'
        elif any(k in title_lower for k in ['product', 'pm', 'product manager']):
            return 'product'
        elif any(k in title_lower for k in ['customer', 'support', 'success', 'service']):
            return 'customer_success'
        else:
            return 'other'

    def _calculate_velocity(self, jobs: List[JobPosting]) -> str:
        """Calculate hiring velocity based on job count."""
        count = len(jobs)

        if count >= 20:
            return 'aggressive'
        elif count >= 10:
            return 'high'
        elif count >= 5:
            return 'medium'
        elif count >= 1:
            return 'low'
        else:
            return 'none'

    def _calculate_signal_strength(
        self,
        jobs: List[JobPosting],
        departments: List[str],
        seniorities: List[str]
    ) -> int:
        """
        Calculate overall hiring signal strength (0-100).
        Higher = stronger intent = better lead.
        """
        score = 0

        # Job count scoring
        job_count = len(jobs)
        if job_count >= 20:
            score += 30
        elif job_count >= 10:
            score += 25
        elif job_count >= 5:
            score += 20
        elif job_count >= 3:
            score += 15
        elif job_count >= 1:
            score += 10

        # Department diversity (hiring across multiple teams = growth)
        score += min(len(departments) * 5, 20)

        # Seniority signals
        if 'executive' in seniorities or 'senior_leadership' in seniorities:
            score += 20  # Hiring leaders = major growth
        if 'senior' in seniorities:
            score += 10
        if 'manager' in seniorities:
            score += 10

        # Marketing/Sales hiring = good for outreach
        if 'marketing' in departments or 'sales' in departments:
            score += 10

        return min(score, 100)


async def find_hiring_companies(
    company_list: List[Dict[str, str]],
    min_signal_strength: int = 20,
    concurrency: int = 5
) -> List[HiringSignal]:
    """
    Batch process companies to find those with hiring intent.

    Args:
        company_list: List of dicts with 'name' and optional 'domain'
        min_signal_strength: Minimum signal strength to include
        concurrency: Number of concurrent requests

    Returns:
        List of companies with hiring signals
    """
    scraper = JobBoardScraper()
    semaphore = asyncio.Semaphore(concurrency)
    results = []

    async def process_company(company: Dict[str, str]) -> Optional[HiringSignal]:
        async with semaphore:
            try:
                signal = await scraper.get_hiring_signal(
                    company_name=company['name'],
                    company_domain=company.get('domain'),
                    location=company.get('location'),
                )
                if signal.signal_strength >= min_signal_strength:
                    return signal
            except Exception as e:
                logger.error(f"Error processing {company['name']}: {e}")
            return None

    tasks = [process_company(c) for c in company_list]
    signals = await asyncio.gather(*tasks)

    return [s for s in signals if s is not None]
