"""Keyed digests for tokens, invite codes and email lookups (never stored in plain text)."""

import hashlib
import hmac
import secrets

from cookcircle_api.settings import get_settings

# No 0/O, 1/I/L: codes are read aloud and typed by people.
_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def digest(value: str, purpose: str) -> str:
    pepper = get_settings().token_pepper.get_secret_value().encode()
    return hmac.new(pepper, f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()


def email_digest(email: str) -> str:
    return digest(email.strip().lower(), "email")


def new_token() -> str:
    return secrets.token_urlsafe(32)


def new_invite_code() -> str:
    return "KITCHEN-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))


def normalize_code(code: str) -> str:
    raw = code.strip().upper().replace(" ", "")
    return raw if raw.startswith("KITCHEN-") else f"KITCHEN-{raw.removeprefix('KITCHEN')}".replace("--", "-")
