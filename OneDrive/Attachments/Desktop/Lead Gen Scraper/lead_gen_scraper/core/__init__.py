"""Core module - shared types, config, and utilities."""
from .models import (
    Company,
    Contact,
    IntentData,
    LeadScore,
    EmailVerification,
)
from .config import Config, get_config
from .logging import setup_logging, get_logger

__all__ = [
    'Company',
    'Contact',
    'IntentData',
    'LeadScore',
    'EmailVerification',
    'Config',
    'get_config',
    'setup_logging',
    'get_logger',
]
