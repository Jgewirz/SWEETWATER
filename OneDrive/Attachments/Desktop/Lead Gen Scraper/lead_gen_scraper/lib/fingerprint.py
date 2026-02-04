"""
Fingerprinting module - Deduplication logic for Leads Finder
Generates unique fingerprints for companies and contacts to prevent duplicates
"""
import hashlib
import re
from typing import Optional
from urllib.parse import urlparse


class LeadFingerprinter:
    """Generate fingerprints for deduplication"""

    # Common business suffixes to normalize
    BUSINESS_SUFFIXES = [
        "inc", "llc", "ltd", "corp", "corporation", "company", "co",
        "incorporated", "limited", "plc", "gmbh", "ag", "sa", "srl",
        "pvt", "pte", "pty", "nv", "bv", "ab", "as", "oy",
    ]

    @staticmethod
    def normalize_text(text: str) -> str:
        """Normalize text for comparison"""
        if not text:
            return ""

        # Convert to lowercase
        text = text.lower().strip()

        # Remove special characters but keep spaces
        text = re.sub(r"[^\w\s]", "", text)

        # Collapse multiple spaces
        text = " ".join(text.split())

        return text

    @classmethod
    def normalize_company_name(cls, name: str) -> str:
        """Normalize company name by removing common suffixes"""
        if not name:
            return ""

        normalized = cls.normalize_text(name)

        # Remove common business suffixes
        words = normalized.split()
        while words and words[-1] in cls.BUSINESS_SUFFIXES:
            words.pop()

        return " ".join(words)

    @staticmethod
    def normalize_domain(domain: str) -> str:
        """Normalize domain for comparison"""
        if not domain:
            return ""

        domain = domain.lower().strip()

        # Remove protocol if present
        if "://" in domain:
            domain = urlparse(domain).netloc or domain

        # Remove www prefix
        if domain.startswith("www."):
            domain = domain[4:]

        # Remove trailing slashes and paths
        domain = domain.split("/")[0]

        # Remove port
        domain = domain.split(":")[0]

        return domain

    @staticmethod
    def normalize_address(address: str) -> str:
        """Normalize address for comparison"""
        if not address:
            return ""

        normalized = LeadFingerprinter.normalize_text(address)

        # Common abbreviation mappings
        abbreviations = {
            "street": "st",
            "avenue": "ave",
            "boulevard": "blvd",
            "drive": "dr",
            "road": "rd",
            "lane": "ln",
            "court": "ct",
            "place": "pl",
            "circle": "cir",
            "suite": "ste",
            "apartment": "apt",
            "building": "bldg",
            "floor": "fl",
            "north": "n",
            "south": "s",
            "east": "e",
            "west": "w",
        }

        words = normalized.split()
        normalized_words = [abbreviations.get(w, w) for w in words]

        return " ".join(normalized_words)

    @staticmethod
    def normalize_email(email: str) -> str:
        """Normalize email for comparison"""
        if not email:
            return ""

        return email.lower().strip()

    @staticmethod
    def normalize_phone(phone: str) -> str:
        """Normalize phone number (keep only digits)"""
        if not phone:
            return ""

        # Keep only digits
        digits = re.sub(r"\D", "", phone)

        # Remove leading 1 for US numbers
        if len(digits) == 11 and digits.startswith("1"):
            digits = digits[1:]

        return digits

    @classmethod
    def company_fingerprint(
        cls,
        name: str,
        domain: Optional[str] = None,
        address: Optional[str] = None,
        phone: Optional[str] = None,
    ) -> str:
        """
        Generate fingerprint for company deduplication.
        Priority: domain > phone > name + address
        """
        # Domain is the strongest identifier
        normalized_domain = cls.normalize_domain(domain) if domain else ""
        if normalized_domain:
            key = f"domain:{normalized_domain}"
            return hashlib.md5(key.encode()).hexdigest()

        # Phone is second strongest
        normalized_phone = cls.normalize_phone(phone) if phone else ""
        if len(normalized_phone) >= 10:
            key = f"phone:{normalized_phone}"
            return hashlib.md5(key.encode()).hexdigest()

        # Fall back to name + address
        normalized_name = cls.normalize_company_name(name)
        normalized_addr = cls.normalize_address(address) if address else ""

        if normalized_addr:
            key = f"name:{normalized_name}|addr:{normalized_addr[:50]}"
        else:
            key = f"name:{normalized_name}"

        return hashlib.md5(key.encode()).hexdigest()

    @classmethod
    def contact_fingerprint(
        cls,
        email: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        company_name: Optional[str] = None,
        linkedin_url: Optional[str] = None,
    ) -> str:
        """
        Generate fingerprint for contact deduplication.
        Priority: email > linkedin > name + company
        """
        # Email is the strongest identifier
        normalized_email = cls.normalize_email(email) if email else ""
        if normalized_email and "@" in normalized_email:
            key = f"email:{normalized_email}"
            return hashlib.md5(key.encode()).hexdigest()

        # LinkedIn URL is second strongest
        if linkedin_url:
            # Extract LinkedIn username/ID
            linkedin_id = linkedin_url.rstrip("/").split("/")[-1].lower()
            if linkedin_id and linkedin_id != "in":
                key = f"linkedin:{linkedin_id}"
                return hashlib.md5(key.encode()).hexdigest()

        # Fall back to name + company
        first = cls.normalize_text(first_name) if first_name else ""
        last = cls.normalize_text(last_name) if last_name else ""
        full_name = f"{first} {last}".strip()

        company = cls.normalize_company_name(company_name) if company_name else ""

        if full_name and company:
            key = f"name:{full_name}|company:{company}"
        elif full_name:
            key = f"name:{full_name}"
        else:
            # Last resort: generate random-ish fingerprint based on any available data
            key = f"unknown:{first}:{last}:{company}"

        return hashlib.md5(key.encode()).hexdigest()

    @staticmethod
    def url_fingerprint(url: str) -> str:
        """Generate fingerprint for URL deduplication"""
        if not url:
            return ""

        # Normalize URL
        url = url.lower().strip()

        # Remove protocol
        if "://" in url:
            url = url.split("://", 1)[1]

        # Remove www
        if url.startswith("www."):
            url = url[4:]

        # Remove trailing slash
        url = url.rstrip("/")

        return hashlib.md5(url.encode()).hexdigest()
