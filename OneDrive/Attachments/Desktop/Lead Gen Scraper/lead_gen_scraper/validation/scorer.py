"""
Lead Quality Scorer - Calculates quality scores for leads (0-100)
Configurable weights based on niche requirements
"""
from dataclasses import dataclass, field
from typing import Dict, Any, Optional


@dataclass
class ScoringWeights:
    """Configurable weights for lead scoring"""

    # Contact information
    has_email: int = 15
    has_verified_email: int = 20
    has_phone: int = 10
    has_verified_phone: int = 15
    has_website: int = 10
    has_linkedin: int = 10

    # Location
    has_address: int = 5
    has_full_address: int = 5  # city + state + postal

    # Business quality signals
    has_rating: int = 5
    high_rating: int = 10  # Rating >= 4.0
    many_reviews: int = 5  # Reviews >= 50
    very_popular: int = 5  # Reviews >= 200

    # Decision maker signals
    is_decision_maker: int = 20
    has_job_title: int = 5
    has_full_name: int = 5

    # Completeness
    has_industry: int = 5
    has_employee_count: int = 5
    has_tech_stack: int = 5

    @classmethod
    def from_dict(cls, weights: Dict[str, int]) -> "ScoringWeights":
        """Create from dictionary (for niche-specific overrides)"""
        default = cls()
        for key, value in weights.items():
            if hasattr(default, key):
                setattr(default, key, value)
        return default


@dataclass
class ScoreBreakdown:
    """Detailed breakdown of how score was calculated"""

    total_score: int
    max_possible: int
    factors: Dict[str, int] = field(default_factory=dict)
    missing: list = field(default_factory=list)


class LeadScorer:
    """Calculates quality scores for companies and contacts"""

    def __init__(self, weights: Optional[ScoringWeights] = None):
        self.weights = weights or ScoringWeights()

    def score_company(
        self,
        company: Dict[str, Any],
        detailed: bool = False,
    ) -> int | ScoreBreakdown:
        """
        Calculate quality score for a company (0-100).
        Returns int by default, ScoreBreakdown if detailed=True.
        """
        score = 0
        factors = {}
        missing = []

        w = self.weights

        # Contact information
        if company.get("email"):
            score += w.has_email
            factors["has_email"] = w.has_email
        else:
            missing.append("email")

        if company.get("phone"):
            score += w.has_phone
            factors["has_phone"] = w.has_phone
        else:
            missing.append("phone")

        if company.get("domain") or company.get("website"):
            score += w.has_website
            factors["has_website"] = w.has_website
        else:
            missing.append("website")

        if company.get("linkedin_url"):
            score += w.has_linkedin
            factors["has_linkedin"] = w.has_linkedin

        # Location
        if company.get("address"):
            score += w.has_address
            factors["has_address"] = w.has_address

        if (
            company.get("city")
            and company.get("state")
            and company.get("postal_code")
        ):
            score += w.has_full_address
            factors["has_full_address"] = w.has_full_address

        # Ratings and reviews
        rating = company.get("google_rating") or company.get("yelp_rating")
        if rating:
            score += w.has_rating
            factors["has_rating"] = w.has_rating

            if float(rating) >= 4.0:
                score += w.high_rating
                factors["high_rating"] = w.high_rating

        reviews = (
            company.get("google_review_count", 0) or 0
        ) + (company.get("yelp_review_count", 0) or 0)

        if reviews >= 50:
            score += w.many_reviews
            factors["many_reviews"] = w.many_reviews

        if reviews >= 200:
            score += w.very_popular
            factors["very_popular"] = w.very_popular

        # Business information
        if company.get("industry"):
            score += w.has_industry
            factors["has_industry"] = w.has_industry

        if company.get("employee_count_range"):
            score += w.has_employee_count
            factors["has_employee_count"] = w.has_employee_count

        technologies = company.get("technologies") or []
        if technologies and len(technologies) > 0:
            score += w.has_tech_stack
            factors["has_tech_stack"] = w.has_tech_stack

        # Cap at 100
        final_score = min(score, 100)

        if detailed:
            return ScoreBreakdown(
                total_score=final_score,
                max_possible=100,
                factors=factors,
                missing=missing,
            )

        return final_score

    def score_contact(
        self,
        contact: Dict[str, Any],
        detailed: bool = False,
    ) -> int | ScoreBreakdown:
        """
        Calculate quality score for a contact (0-100).
        Returns int by default, ScoreBreakdown if detailed=True.
        """
        score = 0
        factors = {}
        missing = []

        w = self.weights

        # Email
        if contact.get("email"):
            score += w.has_email
            factors["has_email"] = w.has_email

            if contact.get("email_status") == "valid":
                score += w.has_verified_email
                factors["has_verified_email"] = w.has_verified_email
        else:
            missing.append("email")

        # Phone
        if contact.get("phone"):
            score += w.has_phone
            factors["has_phone"] = w.has_phone

            if contact.get("phone_status") in ("valid", "mobile"):
                score += w.has_verified_phone
                factors["has_verified_phone"] = w.has_verified_phone
        else:
            missing.append("phone")

        # Social
        if contact.get("linkedin_url"):
            score += w.has_linkedin
            factors["has_linkedin"] = w.has_linkedin

        # Name completeness
        if contact.get("first_name") and contact.get("last_name"):
            score += w.has_full_name
            factors["has_full_name"] = w.has_full_name
        elif contact.get("full_name"):
            score += w.has_full_name
            factors["has_full_name"] = w.has_full_name

        # Job title
        if contact.get("job_title"):
            score += w.has_job_title
            factors["has_job_title"] = w.has_job_title

        # Decision maker detection
        seniority = (contact.get("seniority_level") or "").lower()
        title = (contact.get("job_title") or "").lower()

        decision_maker_titles = [
            "ceo", "cto", "cfo", "coo", "cmo", "founder", "owner",
            "president", "partner", "director", "vp", "vice president",
            "head of", "managing", "principal", "chief",
        ]

        is_decision_maker = (
            seniority in ("c-level", "vp", "director")
            or any(dm in title for dm in decision_maker_titles)
            or contact.get("is_decision_maker", False)
        )

        if is_decision_maker:
            score += w.is_decision_maker
            factors["is_decision_maker"] = w.is_decision_maker

        # Cap at 100
        final_score = min(score, 100)

        if detailed:
            return ScoreBreakdown(
                total_score=final_score,
                max_possible=100,
                factors=factors,
                missing=missing,
            )

        return final_score

    def classify_quality(self, score: int) -> str:
        """Classify lead quality based on score"""
        if score >= 80:
            return "excellent"
        elif score >= 60:
            return "good"
        elif score >= 40:
            return "fair"
        elif score >= 20:
            return "poor"
        else:
            return "very_poor"


# Default scorer instance
default_scorer = LeadScorer()
