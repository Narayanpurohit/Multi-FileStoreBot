"""Backward-compatible Fernet encryption for bot tokens and shortener API keys."""
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from config import ENCRYPTION_KEY, LOGGER

log = LOGGER(__name__)
_PREFIX = "fernet:v1:"
_cipher = None


def _get_cipher():
    global _cipher
    if _cipher is not None:
        return _cipher
    key = ENCRYPTION_KEY.strip() if ENCRYPTION_KEY else ""
    if not key:
        key_path = Path(__file__).resolve().parents[1] / ".secret_key"
        try:
            key = key_path.read_text(encoding="utf-8").strip()
        except OSError:
            key = ""
    if not key:
        return None
    try:
        _cipher = Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        log.error("Invalid ENCRYPTION_KEY; token encryption is disabled.")
        return None
    return _cipher


def encrypt_token(token: str) -> str:
    """Encrypt new secrets; preserve compatibility if no key is configured."""
    if not token:
        return ""
    cipher = _get_cipher()
    if cipher is None:
        return token
    return _PREFIX + cipher.encrypt(token.encode("utf-8")).decode("ascii")


def decrypt_token(encrypted: str) -> str:
    """Decrypt versioned secrets and pass through legacy plaintext records."""
    if not encrypted:
        return ""
    if not encrypted.startswith(_PREFIX):
        return encrypted
    cipher = _get_cipher()
    if cipher is None:
        raise RuntimeError("Encrypted bot secret found but ENCRYPTION_KEY is unavailable")
    try:
        return cipher.decrypt(encrypted[len(_PREFIX):].encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError) as exc:
        raise ValueError("Stored secret could not be decrypted") from exc


def mask_token(token: str) -> str:
    if not token or ":" not in token:
        return "****"
    bot_id, secret = token.split(":", 1)
    return f"{bot_id}:****...{secret[-4:]}" if len(secret) > 4 else f"{bot_id}:****"


def mask_api_key(key: str) -> str:
    if not key:
        return "Not set"
    return f"****{key[-4:]}" if len(key) > 4 else "****"
