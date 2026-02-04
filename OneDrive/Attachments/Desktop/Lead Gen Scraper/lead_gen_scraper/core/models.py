"""
Core Data Models - Unified types for the lead generation system.

All components use these shared models for consistency.
"""
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


class IntentLevel(Enum):
    """Lead intent classification."""
    HOT = "hot"           # 80-100: High priority
    WARM = "warm"         # 50-79: Good opportunity
    LUKEWARM = "lukewarm" # 25-49: Worth pursuing
    COLD = "cold"         # 0-24: Low priority


class EmailConfidence(Enum):
    """Email verification confidence level."""
    VERIFIED = "verified"     # 95%+ - SMTP confirmed
    LIKELY = "likely"         # 70-94% - Pattern + MX valid
    POSSIBLE = "possible"     # 40-69% - Pattern only
    GUESS = "guess"           # <40% - Best guess
    INVALID = "invalid"       # Confirmed invalid


class LeadSource(Enum):
    """Source of lead data."""
    LINKEDIN = "linkedin"
    GOOGLE_MAPS = "google_maps"
    WEBSITE = "website"
    CLUTCH = "clutch"
    INDEED = "indeed"
    MANUAL = "manual"


@dataclass
class EmailVerification:
    """Result of email verification."""
    email: str
    is_valid: bool = False
    confidence: float = 0.0
    confidence_level: EmailConfidence = EmailConfidence.GUESS

    # Verification details
    syntax_valid: bool = False
    mx_valid: bool = False
    smtp_valid: Optional[bool] = None
    is_catchall: bool = False
    is_disposable: bool = False

    # Metadata
    verification_method: str = "none"
    verified_at: datetime = field(default_factory=datetime.now)
    error: Optional[str] = None


@dataclass
class IntentData:
    """Intent signals for a company."""
    score: int = 0
    level: IntentLevel = IntentLevel.COLD

    # Signal counts
    hiring_jobs: int = 0
    hiring_departments: List[str] = field(default_factory=list)
    has_funding: bool = False
    funding_amount: Optional[str] = None

    # Tech stack
    technologies: List[str] = field(default_factory=list)
    has_marketing_automation: bool = False
    has_crm: bool = False

    # Opportunity
    primary_opportunity: Optional[str] = None
    messaging_angles: List[str] = field(default_factory=list)

    detected_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON storage."""
        return {
            'score': self.score,
            'level': self.level.value,
            'hiring_jobs': self.hiring_jobs,
            'hiring_departments': self.hiring_departments,
            'has_funding': self.has_funding,
            'funding_amount': self.funding_amount,
            'technologies': self.technologies,
            'primary_opportunity': self.primary_opportunity,
            'messaging_angles': self.messaging_angles,
        }


@dataclass
class Contact:
    """A contact/person at a company."""
    # Identity
    first_name: str
    last_name: str
    full_name: Optional[str] = None

    # Work info
    company_id: Optional[int] = None
    job_title: Optional[str] = None
    department: Optional[str] = None
    seniority: Optional[str] = None  # executive, senior, mid, junior

    # Contact info
    email: Optional[str] = None
    email_verification: Optional[EmailVerification] = None
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None

    # Metadata
    source: LeadSource = LeadSource.MANUAL
    fingerprint: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    # Scoring
    is_decision_maker: bool = False
    contact_score: int = 0

    def __post_init__(self):
        """Generate full name and fingerprint if not provided."""
        if not self.full_name:
            self.full_name = f"{self.first_name} {self.last_name}".strip()

        if not self.fingerprint:
            self.fingerprint = self._generate_fingerprint()

        self._calculate_score()

    def _generate_fingerprint(self) -> str:
        """Generate unique fingerprint for deduplication."""
        if self.linkedin_url:
            return f"linkedin:{self.linkedin_url}"
        elif self.email:
            return f"email:{self.email.lower()}"
        else:
            name_key = f"{self.first_name}_{self.last_name}".lower()
            return f"name:{name_key}:{self.company_id or 'unknown'}"

    def _calculate_score(self) -> None:
        """Calculate contact quality score (0-100)."""
        score = 0

        # Email verification
        if self.email_verification:
            if self.email_verification.confidence_level == EmailConfidence.VERIFIED:
                score += 30
            elif self.email_verification.confidence_level == EmailConfidence.LIKELY:
                score += 20
            elif self.email_verification.confidence_level == EmailConfidence.POSSIBLE:
                score += 10
        elif self.email:
            score += 5

        # LinkedIn presence
        if self.linkedin_url:
            score += 15

        # Title/seniority
        if self.seniority in ('executive', 'senior_leadership'):
            score += 25
            self.is_decision_maker = True
        elif self.seniority == 'senior':
            score += 15
        elif self.seniority == 'manager':
            score += 10
            self.is_decision_maker = True

        # Data completeness
        if self.phone:
            score += 10
        if self.job_title:
            score += 5

        self.contact_score = min(score, 100)


@dataclass
class Company:
    """A company/business lead."""
    # Identity
    id: Optional[int] = None
    name: str = ""
    domain: Optional[str] = None

    # Business info
    industry: Optional[str] = None
    description: Optional[str] = None
    employee_count: Optional[str] = None  # "1-10", "11-50", etc.
    revenue_range: Optional[str] = None
    founded_year: Optional[int] = None

    # Location
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: str = "USA"

    # Contact info
    phone: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    linkedin_url: Optional[str] = None

    # Social
    facebook_url: Optional[str] = None
    twitter_url: Optional[str] = None

    # Contacts at company
    contacts: List[Contact] = field(default_factory=list)

    # Intent data
    intent: Optional[IntentData] = None

    # Metadata
    source: LeadSource = LeadSource.MANUAL
    source_url: Optional[str] = None
    fingerprint: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    # Scoring
    lead_score: int = 0

    def __post_init__(self):
        """Generate fingerprint and calculate score."""
        if not self.fingerprint:
            self.fingerprint = self._generate_fingerprint()

        self._calculate_score()

    def _generate_fingerprint(self) -> str:
        """Generate unique fingerprint for deduplication."""
        if self.domain:
            return f"domain:{self.domain.lower()}"
        elif self.linkedin_url:
            return f"linkedin:{self.linkedin_url}"
        else:
            name_key = self.name.lower().replace(' ', '_')[:50]
            return f"name:{name_key}"

    def _calculate_score(self) -> None:
        """Calculate overall lead score (0-100)."""
        score = 0

        # Intent score (0-40 points)
        if self.intent:
            score += min(self.intent.score * 0.4, 40)

        # Contact quality (0-30 points)
        if self.contacts:
            decision_makers = sum(1 for c in self.contacts if c.is_decision_maker)
            verified_emails = sum(1 for c in self.contacts
                                  if c.email_verification and
                                  c.email_verification.confidence_level == EmailConfidence.VERIFIED)

            score += min(decision_makers * 10, 15)
            score += min(verified_emails * 5, 15)

        # Data completeness (0-20 points)
        if self.domain:
            score += 5
        if self.linkedin_url:
            score += 5
        if self.phone:
            score += 3
        if self.employee_count:
            score += 2
        if self.industry:
            score += 2
        if self.city:
            score += 3

        # Business signals (0-10 points)
        if self.intent and self.intent.has_funding:
            score += 5
        if self.intent and self.intent.has_marketing_automation:
            score += 3
        if self.intent and self.intent.hiring_jobs > 0:
            score += min(self.intent.hiring_jobs, 5)

        self.lead_score = min(int(score), 100)

    def add_contact(self, contact: Contact) -> None:
        """Add a contact to this company."""
        contact.company_id = self.id
        self.contacts.append(contact)
        self._calculate_score()  # Recalculate with new contact


@dataclass
class LeadScore:
    """Detailed lead scoring breakdown."""
    total_score: int = 0

    # Component scores
    intent_score: int = 0
    contact_score: int = 0
    completeness_score: int = 0
    engagement_score: int = 0

    # Qualifiers
    has_verified_email: bool = False
    has_decision_maker: bool = False
    has_intent_signals: bool = False

    # Classification
    grade: str = "D"  # A, B, C, D, F
    priority: int = 4  # 1 (highest) to 5 (lowest)

    def calculate(self, company: Company) -> None:
        """Calculate all scores from company data."""
        self.intent_score = company.intent.score if company.intent else 0

        # Contact score
        if company.contacts:
            self.contact_score = sum(c.contact_score for c in company.contacts) // len(company.contacts)
            self.has_verified_email = any(
                c.email_verification and
                c.email_verification.confidence_level == EmailConfidence.VERIFIED
                for c in company.contacts
            )
            self.has_decision_maker = any(c.is_decision_maker for c in company.contacts)

        # Intent signals
        self.has_intent_signals = self.intent_score >= 25

        # Total
        self.total_score = company.lead_score

        # Grade
        if self.total_score >= 80:
            self.grade = "A"
            self.priority = 1
        elif self.total_score >= 60:
            self.grade = "B"
            self.priority = 2
        elif self.total_score >= 40:
            self.grade = "C"
            self.priority = 3
        elif self.total_score >= 20:
            self.grade = "D"
            self.priority = 4
        else:
            self.grade = "F"
            self.priority = 5
