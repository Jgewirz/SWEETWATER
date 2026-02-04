"""
Lead Deduplicator - Prevent duplicate entries using fingerprinting
"""
from typing import Set, Optional, List, Dict, Any
from ..lib.fingerprint import LeadFingerprinter


class LeadDeduplicator:
    """
    Handles deduplication of leads using fingerprinting.
    Maintains in-memory cache of seen fingerprints for fast checks.
    """

    def __init__(self):
        self.seen_companies: Set[str] = set()
        self.seen_contacts: Set[str] = set()
        self.fingerprinter = LeadFingerprinter()

    def load_existing_fingerprints(
        self,
        company_fingerprints: List[str],
        contact_fingerprints: List[str],
    ) -> None:
        """Load existing fingerprints from database"""
        self.seen_companies = set(company_fingerprints)
        self.seen_contacts = set(contact_fingerprints)
        print(
            f"[Dedup] Loaded {len(self.seen_companies)} company fingerprints, "
            f"{len(self.seen_contacts)} contact fingerprints"
        )

    def is_duplicate_company(
        self,
        name: str,
        domain: Optional[str] = None,
        address: Optional[str] = None,
        phone: Optional[str] = None,
    ) -> tuple[bool, str]:
        """
        Check if company is a duplicate.
        Returns (is_duplicate, fingerprint)
        """
        fingerprint = self.fingerprinter.company_fingerprint(
            name=name,
            domain=domain,
            address=address,
            phone=phone,
        )

        is_duplicate = fingerprint in self.seen_companies
        return is_duplicate, fingerprint

    def is_duplicate_contact(
        self,
        email: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        company_name: Optional[str] = None,
        linkedin_url: Optional[str] = None,
    ) -> tuple[bool, str]:
        """
        Check if contact is a duplicate.
        Returns (is_duplicate, fingerprint)
        """
        fingerprint = self.fingerprinter.contact_fingerprint(
            email=email,
            first_name=first_name,
            last_name=last_name,
            company_name=company_name,
            linkedin_url=linkedin_url,
        )

        is_duplicate = fingerprint in self.seen_contacts
        return is_duplicate, fingerprint

    def mark_company_seen(self, fingerprint: str) -> None:
        """Mark a company fingerprint as seen"""
        self.seen_companies.add(fingerprint)

    def mark_contact_seen(self, fingerprint: str) -> None:
        """Mark a contact fingerprint as seen"""
        self.seen_contacts.add(fingerprint)

    def deduplicate_companies(
        self,
        companies: List[Dict[str, Any]],
    ) -> tuple[List[Dict[str, Any]], int]:
        """
        Deduplicate a list of companies.
        Returns (unique_companies, duplicate_count)
        """
        unique = []
        duplicates = 0

        for company in companies:
            is_dup, fingerprint = self.is_duplicate_company(
                name=company.get("name", ""),
                domain=company.get("domain"),
                address=company.get("address"),
                phone=company.get("phone"),
            )

            if is_dup:
                duplicates += 1
                continue

            # Add fingerprint to company data
            company["fingerprint"] = fingerprint

            # Mark as seen
            self.mark_company_seen(fingerprint)

            unique.append(company)

        return unique, duplicates

    def deduplicate_contacts(
        self,
        contacts: List[Dict[str, Any]],
    ) -> tuple[List[Dict[str, Any]], int]:
        """
        Deduplicate a list of contacts.
        Returns (unique_contacts, duplicate_count)
        """
        unique = []
        duplicates = 0

        for contact in contacts:
            is_dup, fingerprint = self.is_duplicate_contact(
                email=contact.get("email"),
                first_name=contact.get("first_name"),
                last_name=contact.get("last_name"),
                company_name=contact.get("company_name"),
                linkedin_url=contact.get("linkedin_url"),
            )

            if is_dup:
                duplicates += 1
                continue

            # Add fingerprint to contact data
            contact["fingerprint"] = fingerprint

            # Mark as seen
            self.mark_contact_seen(fingerprint)

            unique.append(contact)

        return unique, duplicates

    def get_stats(self) -> Dict[str, int]:
        """Get deduplication stats"""
        return {
            "companies_seen": len(self.seen_companies),
            "contacts_seen": len(self.seen_contacts),
        }

    def clear(self) -> None:
        """Clear all fingerprint caches"""
        self.seen_companies.clear()
        self.seen_contacts.clear()
