"""Password policy and one-time recovery material."""
import hashlib
import secrets

import bcrypt
import config


class Denied(Exception):
    """Only safe, user-facing messages belong in this exception."""


def validate(value, confirmation):
    if len(value) < 12 or not value.strip():
        raise Denied("Use at least 12 characters, including a non-space character.")
    if len(value.encode()) > 72:
        raise Denied("Use at most 72 UTF-8 bytes. Some characters use multiple bytes.")
    if value != confirmation:
        raise Denied("The new passwords do not match.")


def strength(value):
    if len(value) < 12 or len(value.encode()) > 72 or not value.strip():
        return "Weak"
    return "Strong" if len(value) >= 18 and len(set(value)) >= 8 else "Moderate"


def hash_password(value):
    validate(value, value)
    return bcrypt.hashpw(value.encode(), bcrypt.gensalt(rounds=max(12, config.BCRYPT_ROUNDS)))


def matches(value, digest):
    raw = value.encode()
    if not raw or len(raw) > 72:
        return False
    try:
        return bcrypt.checkpw(raw, digest)
    except ValueError:
        return False


def recovery_digest(code):
    return hashlib.sha256(code.strip().encode()).digest()


def new_code():
    code = secrets.token_urlsafe(32)
    return code, recovery_digest(code)
