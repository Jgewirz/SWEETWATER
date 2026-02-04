"""
Lead Enrichment Module
Provides email discovery, verification, and waterfall enrichment capabilities.
"""

from .pattern_generator import (
    PatternGenerator,
    generate_email_permutations,
    detect_pattern_from_email,
    detect_pattern_from_samples,
    normalize_name,
    validate_email_syntax,
    extract_domain_from_email,
    extract_domain_from_url,
    COMMON_PATTERNS,
)

from .email_verifier import (
    EmailVerifier,
    VerificationResult,
    validate_syntax,
    get_mx_records,
    quick_verify,
    is_disposable_domain,
    is_role_based_email,
)

from .waterfall import (
    WaterfallEnrichmentEngine,
    EnrichmentResult,
    EnrichmentInput,
    EnrichmentProvider,
    PatternEnrichmentProvider,
    HunterIOProvider,
    LinkedInEnrichmentProvider,
    WebsiteEnrichmentProvider,
)

__all__ = [
    # Pattern Generator
    'PatternGenerator',
    'generate_email_permutations',
    'detect_pattern_from_email',
    'detect_pattern_from_samples',
    'normalize_name',
    'validate_email_syntax',
    'extract_domain_from_email',
    'extract_domain_from_url',
    'COMMON_PATTERNS',

    # Email Verifier
    'EmailVerifier',
    'VerificationResult',
    'validate_syntax',
    'get_mx_records',
    'quick_verify',
    'is_disposable_domain',
    'is_role_based_email',

    # Waterfall Enrichment
    'WaterfallEnrichmentEngine',
    'EnrichmentResult',
    'EnrichmentInput',
    'EnrichmentProvider',
    'PatternEnrichmentProvider',
    'HunterIOProvider',
    'LinkedInEnrichmentProvider',
    'WebsiteEnrichmentProvider',
]
