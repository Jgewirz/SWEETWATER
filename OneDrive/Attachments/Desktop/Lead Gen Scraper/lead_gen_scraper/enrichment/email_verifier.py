"""
Email Verifier - Multi-layer email verification with MX and SMTP checks
"""
import asyncio
import dns.resolver
import socket
import smtplib
import re
from typing import Optional, List, Tuple
from dataclasses import dataclass, field
from email.utils import parseaddr
import logging

logger = logging.getLogger(__name__)


@dataclass
class VerificationResult:
    """Result of email verification."""
    email: str
    is_valid: bool = False
    syntax_valid: bool = False
    mx_valid: bool = False
    smtp_valid: Optional[bool] = None
    is_catchall: Optional[bool] = None
    is_disposable: bool = False
    is_role_based: bool = False
    confidence: float = 0.0
    mx_records: List[str] = field(default_factory=list)
    error: Optional[str] = None
    verification_method: str = 'unknown'


# Common disposable email domains
DISPOSABLE_DOMAINS = {
    'mailinator.com', 'guerrillamail.com', 'tempmail.com', '10minutemail.com',
    'throwaway.email', 'fakeinbox.com', 'trashmail.com', 'yopmail.com',
    'temp-mail.org', 'getnada.com', 'maildrop.cc', 'dispostable.com',
}

# Role-based email prefixes (generic, not personal)
ROLE_PREFIXES = {
    'info', 'contact', 'support', 'sales', 'admin', 'help', 'hello',
    'team', 'office', 'billing', 'hr', 'jobs', 'careers', 'press',
    'media', 'marketing', 'legal', 'abuse', 'noreply', 'no-reply',
    'webmaster', 'postmaster', 'hostmaster', 'enquiries', 'inquiries',
}


def validate_syntax(email: str) -> bool:
    """Validate email syntax."""
    if not email:
        return False

    # Basic regex check
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    if not re.match(pattern, email):
        return False

    # Check using email.utils
    name, addr = parseaddr(email)
    if not addr or addr != email:
        return False

    return True


def is_disposable_domain(domain: str) -> bool:
    """Check if domain is a known disposable email provider."""
    return domain.lower() in DISPOSABLE_DOMAINS


def is_role_based_email(email: str) -> bool:
    """Check if email is a role-based (generic) address."""
    if not email or '@' not in email:
        return False

    local_part = email.split('@')[0].lower()

    # Check exact matches
    if local_part in ROLE_PREFIXES:
        return True

    # Check prefixes with numbers (e.g., info1, support2)
    for prefix in ROLE_PREFIXES:
        if local_part.startswith(prefix) and local_part[len(prefix):].isdigit():
            return True

    return False


async def get_mx_records(domain: str, timeout: float = 5.0) -> List[str]:
    """
    Get MX records for a domain.

    Returns:
        List of mail server hostnames, sorted by priority
    """
    try:
        resolver = dns.resolver.Resolver()
        resolver.timeout = timeout
        resolver.lifetime = timeout

        # Run DNS query in thread pool to not block
        loop = asyncio.get_event_loop()
        answers = await loop.run_in_executor(
            None,
            lambda: resolver.resolve(domain, 'MX')
        )

        # Sort by priority and extract hostnames
        mx_records = sorted(answers, key=lambda x: x.preference)
        return [str(mx.exchange).rstrip('.') for mx in mx_records]

    except dns.resolver.NXDOMAIN:
        logger.debug(f"Domain {domain} does not exist")
        return []
    except dns.resolver.NoAnswer:
        logger.debug(f"No MX records for {domain}")
        return []
    except dns.resolver.NoNameservers:
        logger.debug(f"No nameservers for {domain}")
        return []
    except Exception as e:
        logger.debug(f"MX lookup error for {domain}: {e}")
        return []


async def smtp_check(
    email: str,
    mx_host: str,
    timeout: float = 10.0,
    sender_email: str = "verify@example.com"
) -> Tuple[bool, Optional[str]]:
    """
    Perform SMTP verification without sending an email.

    Returns:
        Tuple of (is_valid, error_message)
    """
    try:
        loop = asyncio.get_event_loop()

        def _smtp_verify():
            try:
                # Connect to SMTP server
                smtp = smtplib.SMTP(timeout=timeout)
                smtp.connect(mx_host, 25)

                # Say hello
                smtp.helo('verify.local')

                # Set sender
                code, _ = smtp.mail(sender_email)
                if code != 250:
                    smtp.quit()
                    return False, f"MAIL FROM rejected: {code}"

                # Check recipient
                code, message = smtp.rcpt(email)
                smtp.quit()

                # 250 = OK, 251 = forwarded
                if code in (250, 251):
                    return True, None
                # 550 = user not found, 553 = mailbox syntax error
                elif code in (550, 551, 552, 553, 554):
                    return False, f"Recipient rejected: {code}"
                # Other codes - uncertain
                else:
                    return None, f"Uncertain response: {code}"

            except smtplib.SMTPServerDisconnected:
                return None, "Server disconnected"
            except smtplib.SMTPConnectError as e:
                return None, f"Connection error: {e}"
            except socket.timeout:
                return None, "Connection timeout"
            except Exception as e:
                return None, str(e)

        result, error = await loop.run_in_executor(None, _smtp_verify)
        return result, error

    except Exception as e:
        return None, str(e)


async def check_catchall(domain: str, mx_host: str, timeout: float = 10.0) -> bool:
    """
    Check if domain is a catch-all (accepts any email).

    Uses a random non-existent email to test.
    """
    import random
    import string

    # Generate random email that shouldn't exist
    random_local = ''.join(random.choices(string.ascii_lowercase + string.digits, k=20))
    random_email = f"{random_local}@{domain}"

    is_valid, _ = await smtp_check(random_email, mx_host, timeout)

    # If random email is accepted, it's a catch-all
    return is_valid is True


class EmailVerifier:
    """
    Multi-layer email verification service.
    """

    def __init__(
        self,
        smtp_enabled: bool = True,
        catchall_check: bool = True,
        timeout: float = 10.0
    ):
        self.smtp_enabled = smtp_enabled
        self.catchall_check = catchall_check
        self.timeout = timeout
        self._catchall_cache: dict = {}

    async def verify(self, email: str) -> VerificationResult:
        """
        Perform comprehensive email verification.

        Checks:
        1. Syntax validation
        2. Disposable domain check
        3. Role-based email check
        4. MX record lookup
        5. SMTP verification (optional)
        6. Catch-all detection (optional)
        """
        email = email.lower().strip()
        result = VerificationResult(email=email)

        # 1. Syntax check
        result.syntax_valid = validate_syntax(email)
        if not result.syntax_valid:
            result.error = "Invalid email syntax"
            result.confidence = 0.0
            return result

        domain = email.split('@')[1]

        # 2. Disposable check
        result.is_disposable = is_disposable_domain(domain)
        if result.is_disposable:
            result.error = "Disposable email domain"
            result.confidence = 0.1
            return result

        # 3. Role-based check
        result.is_role_based = is_role_based_email(email)

        # 4. MX record lookup
        result.mx_records = await get_mx_records(domain, self.timeout)
        result.mx_valid = len(result.mx_records) > 0

        if not result.mx_valid:
            result.error = "No MX records found"
            result.confidence = 0.1
            return result

        # At this point, we have valid syntax and MX records
        result.verification_method = 'mx_lookup'
        result.confidence = 0.6

        # 5. SMTP verification (if enabled)
        if self.smtp_enabled and result.mx_records:
            mx_host = result.mx_records[0]

            smtp_valid, smtp_error = await smtp_check(
                email, mx_host, self.timeout
            )

            result.smtp_valid = smtp_valid

            if smtp_valid is True:
                result.verification_method = 'smtp'
                result.confidence = 0.95
            elif smtp_valid is False:
                result.is_valid = False
                result.error = smtp_error
                result.confidence = 0.1
                return result
            # If smtp_valid is None, we couldn't determine (keep MX confidence)

        # 6. Catch-all detection
        if self.catchall_check and result.mx_records:
            mx_host = result.mx_records[0]

            # Check cache first
            if domain in self._catchall_cache:
                result.is_catchall = self._catchall_cache[domain]
            else:
                result.is_catchall = await check_catchall(domain, mx_host, self.timeout)
                self._catchall_cache[domain] = result.is_catchall

            # Reduce confidence for catch-all domains
            if result.is_catchall:
                result.confidence = min(result.confidence, 0.7)
                result.verification_method = 'mx_catchall'

        # Final validity determination
        result.is_valid = (
            result.syntax_valid and
            result.mx_valid and
            result.smtp_valid is not False and
            not result.is_disposable
        )

        return result

    async def verify_batch(
        self,
        emails: List[str],
        concurrency: int = 5
    ) -> List[VerificationResult]:
        """
        Verify multiple emails with concurrency control.
        """
        semaphore = asyncio.Semaphore(concurrency)

        async def verify_with_semaphore(email: str) -> VerificationResult:
            async with semaphore:
                return await self.verify(email)

        tasks = [verify_with_semaphore(email) for email in emails]
        return await asyncio.gather(*tasks)

    def clear_cache(self):
        """Clear the catch-all cache."""
        self._catchall_cache.clear()


# Quick verification function
async def quick_verify(email: str) -> bool:
    """Quick email verification - syntax and MX only."""
    if not validate_syntax(email):
        return False

    domain = email.split('@')[1]
    mx_records = await get_mx_records(domain)

    return len(mx_records) > 0
