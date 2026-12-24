import base64
import hashlib
import hmac
import secrets
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, MultiFernet

from .config import settings

_hasher = PasswordHasher()
_DUMMY = _hasher.hash("no such user")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    """Takes the same time whether or not the account exists."""
    try:
        return _hasher.verify(stored or _DUMMY, password) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@lru_cache
def _box() -> MultiFernet:
    return MultiFernet([Fernet(k.strip()) for k in settings().encryption_keys.split(",") if k.strip()])


def encrypt(value: str) -> str:
    return _box().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _box().decrypt(value.encode()).decode()


def sign(purpose: str, value: str) -> str:
    mac = hmac.new(settings().link_signing_key.encode(), f"{purpose}:{value}".encode(), hashlib.sha256)
    return f"{value}.{base64.urlsafe_b64encode(mac.digest()[:18]).decode()}"


def unsign(purpose: str, signed: str) -> str | None:
    value, _, _ = signed.rpartition(".")
    return value if value and hmac.compare_digest(sign(purpose, value).encode(), signed.encode()) else None
