"""Security primitives: password hashing, input validation, and prompt-injection delimiters."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime

from contentmemory.ingestion import VALID_CHANNELS, _validate_iso_date

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
POST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
WORKSPACE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")

PBKDF2_ITERATIONS = 260_000
MAX_CSV_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_CSV_ROWS = 1000


class SecurityValidationError(ValueError):
    """Raised when user-supplied input fails server-side validation."""


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    if len(password) < 8 or len(password) > 128:
        raise SecurityValidationError("Password must be between 8 and 128 characters.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password in constant time against a stored PBKDF2-SHA256 hash."""
    try:
        scheme, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        actual_hex = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        ).hex()
        return hmac.compare_digest(actual_hex, expected_hex)
    except (ValueError, TypeError):
        return False


def validate_username(raw: str) -> str:
    cleaned = (raw or "").strip().lower()
    if not USERNAME_RE.match(cleaned):
        raise SecurityValidationError(
            "Username must be 3-32 chars (lowercase letters, digits, '.', '_', '-') starting with a letter/digit."
        )
    return cleaned


def validate_workspace_slug(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().lower()).strip("-")[:48]
    if not WORKSPACE_SLUG_RE.match(cleaned):
        raise SecurityValidationError(
            "Workspace name must contain at least 2 alphanumeric characters."
        )
    return cleaned


def validate_post_id(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not POST_ID_RE.match(cleaned):
        raise SecurityValidationError(
            "Post ID must be 1-64 chars (letters, digits, '-', '_') starting with a letter or digit."
        )
    return cleaned


def validate_text_field(raw: str, *, field_name: str, min_len: int = 1, max_len: int = 2000) -> str:
    cleaned = (raw or "").strip()
    if len(cleaned) < min_len:
        raise SecurityValidationError(f"{field_name} must be at least {min_len} character(s).")
    if len(cleaned) > max_len:
        raise SecurityValidationError(f"{field_name} cannot exceed {max_len} characters.")
    return cleaned


def validate_channel(raw: str) -> str:
    cleaned = (raw or "").strip().lower()
    if cleaned not in VALID_CHANNELS:
        raise SecurityValidationError(f"Channel must be one of {sorted(VALID_CHANNELS)}.")
    return cleaned


def validate_publish_date(raw: str) -> str:
    try:
        return _validate_iso_date(raw)
    except ValueError as exc:
        raise SecurityValidationError(str(exc)) from exc


def validate_csv_upload(raw_bytes: bytes) -> str:
    if not raw_bytes:
        raise SecurityValidationError("Uploaded CSV file is empty.")
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise SecurityValidationError("Uploaded CSV exceeds the 2 MB maximum size.")
    text = raw_bytes.decode("utf-8", errors="replace")
    if len(text.splitlines()) > MAX_CSV_ROWS + 1:
        raise SecurityValidationError(f"Uploaded CSV exceeds maximum {MAX_CSV_ROWS} rows.")
    return text


def wrap_untrusted_memory_data(text: str) -> str:
    """Wrap retained memory text in explicit data delimiters to mitigate indirect prompt injection."""
    safe = (text or "").replace("</memory_data>", "[/memory_data]")
    return f"<memory_data>\n{safe}\n</memory_data>"
