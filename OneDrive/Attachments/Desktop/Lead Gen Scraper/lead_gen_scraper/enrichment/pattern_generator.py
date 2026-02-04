"""
Email Pattern Generator - Generates and detects email patterns for companies
"""
import re
from typing import List, Optional, Dict, Tuple
from dataclasses import dataclass
import hashlib


@dataclass
class EmailPattern:
    """Represents an email pattern template"""
    template: str  # e.g., '{first}.{last}'
    name: str      # e.g., 'firstname.lastname'
    priority: int  # Lower = more common


# Common email patterns ordered by frequency
COMMON_PATTERNS: List[EmailPattern] = [
    EmailPattern('{first}.{last}', 'firstname.lastname', 1),
    EmailPattern('{f}{last}', 'flastname', 2),
    EmailPattern('{first}{last}', 'firstnamelastname', 3),
    EmailPattern('{first}_{last}', 'firstname_lastname', 4),
    EmailPattern('{last}.{first}', 'lastname.firstname', 5),
    EmailPattern('{f}.{last}', 'f.lastname', 6),
    EmailPattern('{first}', 'firstname', 7),
    EmailPattern('{last}{f}', 'lastnamef', 8),
    EmailPattern('{first}{l}', 'firstnamel', 9),
    EmailPattern('{f}_{last}', 'f_lastname', 10),
    EmailPattern('{last}_{first}', 'lastname_firstname', 11),
    EmailPattern('{last}', 'lastname', 12),
]


def normalize_name(name: str) -> str:
    """Normalize a name for email generation."""
    if not name:
        return ''
    # Remove accents, special chars, convert to lowercase
    name = name.lower().strip()
    # Remove common suffixes
    name = re.sub(r'\s+(jr|sr|ii|iii|iv|phd|md|esq)\.?$', '', name, flags=re.IGNORECASE)
    # Keep only alphanumeric
    name = re.sub(r'[^a-z0-9]', '', name)
    return name


def generate_email_permutations(
    first_name: str,
    last_name: str,
    domain: str,
    max_permutations: int = 10
) -> List[Dict[str, any]]:
    """
    Generate all possible email permutations for a person.

    Args:
        first_name: Person's first name
        last_name: Person's last name
        domain: Company email domain
        max_permutations: Maximum number of emails to generate

    Returns:
        List of dicts with 'email', 'pattern', 'priority'
    """
    first = normalize_name(first_name)
    last = normalize_name(last_name)

    if not first or not last or not domain:
        return []

    # Clean domain
    domain = domain.lower().strip()
    if domain.startswith('www.'):
        domain = domain[4:]

    permutations = []

    for pattern in COMMON_PATTERNS[:max_permutations]:
        try:
            local_part = pattern.template.format(
                first=first,
                last=last,
                f=first[0] if first else '',
                l=last[0] if last else '',
            )

            email = f"{local_part}@{domain}"

            permutations.append({
                'email': email,
                'pattern': pattern.template,
                'pattern_name': pattern.name,
                'priority': pattern.priority,
            })
        except (IndexError, KeyError):
            continue

    return permutations


def detect_pattern_from_email(email: str) -> Optional[Tuple[str, str]]:
    """
    Detect which pattern an email follows.

    Returns:
        Tuple of (pattern_template, pattern_name) or None
    """
    if not email or '@' not in email:
        return None

    local_part, domain = email.lower().split('@', 1)

    # Common pattern detection rules
    patterns_detected = []

    # Check for dot separator
    if '.' in local_part:
        parts = local_part.split('.')
        if len(parts) == 2:
            if len(parts[0]) == 1:
                patterns_detected.append(('{f}.{last}', 'f.lastname'))
            elif len(parts[1]) == 1:
                patterns_detected.append(('{first}.{l}', 'firstname.l'))
            else:
                # Could be first.last or last.first
                patterns_detected.append(('{first}.{last}', 'firstname.lastname'))

    # Check for underscore separator
    elif '_' in local_part:
        parts = local_part.split('_')
        if len(parts) == 2:
            if len(parts[0]) == 1:
                patterns_detected.append(('{f}_{last}', 'f_lastname'))
            else:
                patterns_detected.append(('{first}_{last}', 'firstname_lastname'))

    # No separator - could be flastname, firstlast, etc.
    else:
        if len(local_part) > 1:
            # Check if starts with single char (likely flastname)
            # This is a heuristic - would need name to confirm
            patterns_detected.append(('{f}{last}', 'flastname'))
            patterns_detected.append(('{first}{last}', 'firstnamelastname'))

    return patterns_detected[0] if patterns_detected else None


def detect_pattern_from_samples(known_emails: List[str]) -> Optional[Dict[str, any]]:
    """
    Analyze multiple known emails to detect company pattern.

    Args:
        known_emails: List of known valid emails from the company

    Returns:
        Dict with 'pattern', 'pattern_name', 'confidence', 'sample_count'
    """
    if not known_emails:
        return None

    pattern_counts = {}

    for email in known_emails:
        result = detect_pattern_from_email(email)
        if result:
            pattern, name = result
            key = (pattern, name)
            pattern_counts[key] = pattern_counts.get(key, 0) + 1

    if not pattern_counts:
        return None

    # Find most common pattern
    most_common = max(pattern_counts.items(), key=lambda x: x[1])
    (pattern, name), count = most_common

    total = len(known_emails)
    confidence = count / total

    return {
        'pattern': pattern,
        'pattern_name': name,
        'confidence': round(confidence, 2),
        'sample_count': count,
        'total_samples': total,
    }


def validate_email_syntax(email: str) -> bool:
    """Basic email syntax validation."""
    if not email:
        return False

    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email))


def extract_domain_from_email(email: str) -> Optional[str]:
    """Extract domain from email address."""
    if not email or '@' not in email:
        return None
    return email.split('@')[1].lower()


def extract_domain_from_url(url: str) -> Optional[str]:
    """Extract domain from website URL."""
    if not url:
        return None

    # Remove protocol
    url = re.sub(r'^https?://', '', url.lower())
    # Remove www
    url = re.sub(r'^www\.', '', url)
    # Get domain part
    domain = url.split('/')[0]
    # Remove port if present
    domain = domain.split(':')[0]

    return domain if domain else None


class PatternGenerator:
    """
    Email pattern generator with domain pattern caching.
    """

    def __init__(self, db=None):
        self.db = db
        self._pattern_cache: Dict[str, Dict] = {}

    async def get_domain_pattern(self, domain: str) -> Optional[Dict]:
        """Get known pattern for a domain from database."""
        if domain in self._pattern_cache:
            return self._pattern_cache[domain]

        if not self.db:
            return None

        row = await self.db.fetchrow(
            """
            SELECT pattern, pattern_name, confidence, sample_count
            FROM lead_domain_patterns
            WHERE domain = $1
            ORDER BY confidence DESC, verified_count DESC
            LIMIT 1
            """,
            domain
        )

        if row:
            result = dict(row)
            self._pattern_cache[domain] = result
            return result

        return None

    async def save_domain_pattern(
        self,
        domain: str,
        pattern: str,
        pattern_name: str,
        confidence: float,
        sample_count: int = 1
    ) -> None:
        """Save or update a domain's email pattern."""
        if not self.db:
            return

        await self.db.execute(
            """
            INSERT INTO lead_domain_patterns (domain, pattern, pattern_name, confidence, sample_count)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (domain, pattern) DO UPDATE SET
                confidence = GREATEST(lead_domain_patterns.confidence, EXCLUDED.confidence),
                sample_count = lead_domain_patterns.sample_count + 1,
                updated_at = NOW()
            """,
            domain, pattern, pattern_name, confidence, sample_count
        )

        # Update cache
        self._pattern_cache[domain] = {
            'pattern': pattern,
            'pattern_name': pattern_name,
            'confidence': confidence,
        }

    async def generate_emails(
        self,
        first_name: str,
        last_name: str,
        domain: str,
        use_known_pattern: bool = True
    ) -> List[Dict]:
        """
        Generate email permutations, prioritizing known patterns.
        """
        permutations = []

        # Check for known pattern first
        if use_known_pattern:
            known_pattern = await self.get_domain_pattern(domain)
            if known_pattern and known_pattern.get('confidence', 0) > 0.7:
                # Generate email using known pattern
                first = normalize_name(first_name)
                last = normalize_name(last_name)

                try:
                    local_part = known_pattern['pattern'].format(
                        first=first,
                        last=last,
                        f=first[0] if first else '',
                        l=last[0] if last else '',
                    )

                    permutations.append({
                        'email': f"{local_part}@{domain}",
                        'pattern': known_pattern['pattern'],
                        'pattern_name': known_pattern.get('pattern_name', ''),
                        'priority': 0,  # Highest priority
                        'confidence': known_pattern.get('confidence', 0.8),
                        'source': 'known_pattern',
                    })
                except (IndexError, KeyError):
                    pass

        # Add standard permutations
        standard = generate_email_permutations(first_name, last_name, domain)
        for p in standard:
            p['source'] = 'generated'
            p['confidence'] = 0.5  # Base confidence for guesses
            permutations.append(p)

        return permutations
