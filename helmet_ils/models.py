"""Domain constants, format scopes (modeled on loc.gov), and validation helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Any


# 16 format scopes observed on https://www.loc.gov/ plus endpoint slugs
LOC_FORMAT_SCOPES: dict[str, str] = {
    "everything": "Everything",
    "audio": "Audio Recordings",
    "books": "Books/Printed Material",
    "film-and-videos": "Films, Videos",
    "legislation": "Legislation",
    "manuscripts": "Manuscripts/Mixed Material",
    "maps": "Maps",
    "notated-music": "Notated Music",
    "newspapers": "Newspapers",
    "periodicals": "Periodicals & Magazines",
    "personal-narratives": "Personal Narratives",
    "photos": "Photos, Prints, Drawings",
    "software": "Software, E-Resources",
    "web-archives": "Web Archives",
    "web-pages": "Web Pages",
    "3d-objects": "3D Objects",
}

VALID_ITEM_STATUSES: frozenset[str] = frozenset(
    {
        "available",
        "on_loan",
        "reserved_for_pickup",
        "in_transit",
        "maintenance",
        "lost",
    }
)

VALID_PATRON_CATEGORIES: frozenset[str] = frozenset(
    {"adult", "child", "researcher", "institutional"}
)

VALID_PATRON_STATUSES: frozenset[str] = frozenset({"active", "blocked", "expired"})

VALID_LANGUAGES: frozenset[str] = frozenset({"fi", "sv", "en", "other"})

VALID_UI_LANGUAGES: frozenset[str] = frozenset({"en-gb", "fi", "sv"})

FINNA_SEARCH_FIELDS: frozenset[str] = frozenset(
    {"allfields", "title", "author", "subject", "isbn"}
)

FINNA_SORT_OPTIONS: frozenset[str] = frozenset(
    {"relevance", "year_desc", "year_asc", "title", "author", "recent"}
)

VALID_DEPARTMENTS: frozenset[str] = frozenset(
    {"Adults", "Children and Youth", "Stacks", "Music & Media", "Archives"}
)


def hash_pin(pin: str) -> str:
    """Hash a patron PIN using salted PBKDF2-HMAC-SHA256."""
    clean = require_non_empty(pin, "pin")
    if len(clean) < 4:
        raise ValidationError("PIN must be at least 4 characters.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", clean.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_pin(pin: str, stored_hash: str) -> bool:
    """Verify a patron PIN against a stored PBKDF2-HMAC-SHA256 hash."""
    if not pin or not stored_hash or "$" not in stored_hash:
        return False
    parts = stored_hash.split("$", 2)
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    _, salt, expected_hex = parts
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(digest.hex(), expected_hex)


class ValidationError(ValueError):
    """Raised when domain input fails validation."""


class NotFoundError(LookupError):
    """Raised when a requested resource does not exist."""


class ConflictError(RuntimeError):
    """Raised when an operation violates circulation or state rules."""


def require_non_empty(value: str | None, field_name: str) -> str:
    """Validate that a string field is non-empty after stripping whitespace."""
    if value is None or not isinstance(value, str) or not value.strip():
        raise ValidationError(f"Field '{field_name}' is required and cannot be empty.")
    return value.strip()


def normalize_format_scope(scope: str | None) -> str:
    """Validate and normalize a loc.gov-compatible format scope."""
    if not scope:
        return "books"
    normalized = scope.strip().lower()
    if normalized not in LOC_FORMAT_SCOPES or normalized == "everything":
        allowed = ", ".join(sorted(k for k in LOC_FORMAT_SCOPES if k != "everything"))
        raise ValidationError(f"Unsupported format_scope {scope!r}. Expected one of: {allowed}")
    return normalized


def normalize_language(lang: str | None) -> str:
    """Validate ISO-like language tag for Helmet multilingual catalog."""
    if not lang:
        return "fi"
    normalized = lang.strip().lower()
    if normalized not in VALID_LANGUAGES:
        raise ValidationError(
            f"Unsupported language {lang!r}. Expected one of: {', '.join(sorted(VALID_LANGUAGES))}"
        )
    return normalized


def parse_positive_int(value: Any, field_name: str) -> int:
    """Parse and validate a positive integer."""
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Field '{field_name}' must be an integer.") from exc
    if parsed <= 0:
        raise ValidationError(f"Field '{field_name}' must be greater than zero.")
    return parsed


@dataclass(frozen=True)
class HealthSnapshot:
    """Deployment readiness status for cloud SaaS or on-premise operations."""

    status: str
    deploy_mode: str
    consortium: str
    database_ok: bool
    title_count: int
    item_count: int
    patron_count: int
