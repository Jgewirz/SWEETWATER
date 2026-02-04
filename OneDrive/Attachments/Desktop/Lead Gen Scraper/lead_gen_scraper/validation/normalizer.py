"""
Data Normalizer - Clean and standardize lead data
"""
import re
from typing import Optional, Dict, Any
from urllib.parse import urlparse
import phonenumbers
from email_validator import validate_email, EmailNotValidError


class DataNormalizer:
    """Normalize and clean lead data"""

    # Seniority level mappings
    SENIORITY_KEYWORDS = {
        "C-Level": [
            "ceo", "cto", "cfo", "coo", "cmo", "cio", "cpo", "cro",
            "chief", "c-suite",
        ],
        "VP": [
            "vp", "vice president", "vice-president", "svp", "evp", "avp",
        ],
        "Director": [
            "director", "head of", "principal",
        ],
        "Manager": [
            "manager", "lead", "supervisor", "team lead",
        ],
        "Staff": [
            "specialist", "analyst", "coordinator", "associate",
            "representative", "executive", "consultant",
        ],
    }

    @staticmethod
    def normalize_name(name: str) -> Dict[str, str]:
        """
        Parse and normalize a name into components.
        Returns dict with first_name, last_name, full_name.
        """
        if not name:
            return {"first_name": "", "last_name": "", "full_name": ""}

        # Clean up
        name = name.strip()
        name = re.sub(r"\s+", " ", name)

        # Remove common titles/suffixes
        titles = ["mr", "mrs", "ms", "dr", "prof", "jr", "sr", "ii", "iii", "iv"]
        words = name.split()
        words = [w for w in words if w.lower().rstrip(".") not in titles]

        if not words:
            return {"first_name": "", "last_name": "", "full_name": name}

        # Simple split: first word is first name, rest is last name
        first_name = words[0].title()
        last_name = " ".join(words[1:]).title() if len(words) > 1 else ""

        return {
            "first_name": first_name,
            "last_name": last_name,
            "full_name": f"{first_name} {last_name}".strip(),
        }

    @staticmethod
    def normalize_email(email: str) -> Dict[str, Any]:
        """
        Validate and normalize email address.
        Returns dict with email, is_valid, domain.
        """
        if not email:
            return {"email": "", "is_valid": False, "domain": ""}

        email = email.lower().strip()

        try:
            # Validate email
            valid = validate_email(email, check_deliverability=False)
            return {
                "email": valid.normalized,
                "is_valid": True,
                "domain": valid.domain,
            }
        except EmailNotValidError:
            return {"email": email, "is_valid": False, "domain": ""}

    @staticmethod
    def normalize_phone(
        phone: str,
        country_code: str = "US",
    ) -> Dict[str, Any]:
        """
        Validate and normalize phone number.
        Returns dict with phone, is_valid, type, formatted.
        """
        if not phone:
            return {
                "phone": "",
                "is_valid": False,
                "type": "unknown",
                "formatted": "",
            }

        try:
            # Parse phone number
            parsed = phonenumbers.parse(phone, country_code)

            # Check if valid
            if not phonenumbers.is_valid_number(parsed):
                return {
                    "phone": phone,
                    "is_valid": False,
                    "type": "unknown",
                    "formatted": "",
                }

            # Determine type
            number_type = phonenumbers.number_type(parsed)
            type_map = {
                phonenumbers.PhoneNumberType.MOBILE: "mobile",
                phonenumbers.PhoneNumberType.FIXED_LINE: "landline",
                phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE: "mobile",
                phonenumbers.PhoneNumberType.VOIP: "voip",
                phonenumbers.PhoneNumberType.TOLL_FREE: "toll_free",
            }
            phone_type = type_map.get(number_type, "unknown")

            # Format
            formatted = phonenumbers.format_number(
                parsed, phonenumbers.PhoneNumberFormat.E164
            )

            return {
                "phone": formatted,
                "is_valid": True,
                "type": phone_type,
                "formatted": phonenumbers.format_number(
                    parsed, phonenumbers.PhoneNumberFormat.NATIONAL
                ),
            }

        except phonenumbers.NumberParseException:
            return {
                "phone": phone,
                "is_valid": False,
                "type": "unknown",
                "formatted": "",
            }

    @staticmethod
    def normalize_url(url: str) -> Dict[str, str]:
        """
        Normalize URL and extract domain.
        Returns dict with url, domain, clean_domain.
        """
        if not url:
            return {"url": "", "domain": "", "clean_domain": ""}

        url = url.strip()

        # Add protocol if missing
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        try:
            parsed = urlparse(url)
            domain = parsed.netloc.lower()

            # Remove www prefix for clean domain
            clean_domain = domain
            if clean_domain.startswith("www."):
                clean_domain = clean_domain[4:]

            return {
                "url": url,
                "domain": domain,
                "clean_domain": clean_domain,
            }
        except Exception:
            return {"url": url, "domain": "", "clean_domain": ""}

    @classmethod
    def detect_seniority(cls, job_title: str) -> str:
        """Detect seniority level from job title"""
        if not job_title:
            return "Unknown"

        title_lower = job_title.lower()

        # Check for founder/owner (special case - treat as C-Level)
        if any(word in title_lower for word in ["founder", "owner", "co-founder"]):
            return "C-Level"

        # Check each seniority level
        for level, keywords in cls.SENIORITY_KEYWORDS.items():
            if any(keyword in title_lower for keyword in keywords):
                return level

        return "Unknown"

    @staticmethod
    def normalize_company_name(name: str) -> str:
        """Normalize company name"""
        if not name:
            return ""

        # Clean up whitespace
        name = re.sub(r"\s+", " ", name.strip())

        # Capitalize properly
        # Handle special cases like "LLC", "Inc", etc.
        words = name.split()
        normalized = []

        uppercase_words = {"llc", "inc", "ltd", "plc", "lp", "llp", "usa", "uk"}

        for word in words:
            if word.lower() in uppercase_words:
                normalized.append(word.upper())
            elif word.isupper() and len(word) > 3:
                # Likely an acronym that was all-caps
                normalized.append(word.title())
            else:
                normalized.append(word.title() if word.islower() else word)

        return " ".join(normalized)

    @staticmethod
    def normalize_address(
        address: str,
        city: Optional[str] = None,
        state: Optional[str] = None,
        postal_code: Optional[str] = None,
    ) -> Dict[str, str]:
        """Normalize address components"""
        result = {
            "address": "",
            "city": "",
            "state": "",
            "postal_code": "",
        }

        if address:
            # Clean up address
            result["address"] = re.sub(r"\s+", " ", address.strip())

        if city:
            result["city"] = city.strip().title()

        if state:
            # Normalize state (handle both "California" and "CA")
            state = state.strip().upper()
            if len(state) > 2:
                state = state.title()
            result["state"] = state

        if postal_code:
            # Clean postal code
            postal = re.sub(r"[^\w-]", "", postal_code.strip())
            result["postal_code"] = postal

        return result

    @classmethod
    def normalize_company_data(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize all company data fields"""
        normalized = data.copy()

        # Name
        if "name" in data:
            normalized["name"] = cls.normalize_company_name(data["name"])

        # Website/Domain
        if "website" in data:
            url_data = cls.normalize_url(data["website"])
            normalized["website"] = url_data["url"]
            if not data.get("domain"):
                normalized["domain"] = url_data["clean_domain"]

        if "domain" in data and not data.get("website"):
            url_data = cls.normalize_url(data["domain"])
            normalized["domain"] = url_data["clean_domain"]

        # Phone
        if "phone" in data:
            phone_data = cls.normalize_phone(data["phone"])
            normalized["phone"] = phone_data["phone"]

        # Email
        if "email" in data:
            email_data = cls.normalize_email(data["email"])
            normalized["email"] = email_data["email"]

        # Address
        addr_data = cls.normalize_address(
            data.get("address", ""),
            data.get("city"),
            data.get("state"),
            data.get("postal_code"),
        )
        normalized.update(addr_data)

        return normalized

    @classmethod
    def normalize_contact_data(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize all contact data fields"""
        normalized = data.copy()

        # Name
        if "full_name" in data:
            name_data = cls.normalize_name(data["full_name"])
            normalized.update(name_data)
        elif "first_name" in data or "last_name" in data:
            first = data.get("first_name", "")
            last = data.get("last_name", "")
            name_data = cls.normalize_name(f"{first} {last}")
            normalized.update(name_data)

        # Email
        if "email" in data:
            email_data = cls.normalize_email(data["email"])
            normalized["email"] = email_data["email"]

        # Phone
        if "phone" in data:
            phone_data = cls.normalize_phone(data["phone"])
            normalized["phone"] = phone_data["phone"]
            normalized["phone_type"] = phone_data["type"]

        # Seniority
        if "job_title" in data and not data.get("seniority_level"):
            normalized["seniority_level"] = cls.detect_seniority(data["job_title"])

        # LinkedIn
        if "linkedin_url" in data:
            url_data = cls.normalize_url(data["linkedin_url"])
            normalized["linkedin_url"] = url_data["url"]

        return normalized
