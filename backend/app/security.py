"""Passwords (scrypt), TOTP (RFC 6238), opaque session tokens, and encryption of broker tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

# ------------------------------------------------------------------ passwords
_N, _R, _P, _DKLEN = 2**14, 8, 1, 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r),
                             p=int(p), dklen=len(bytes.fromhex(dk)))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), dk)


def password_problem(password: str) -> str | None:
    if len(password) < 12:
        return "Password must be at least 12 characters."
    return None


# ------------------------------------------------------------------ TOTP
STEP = 30


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[off:off + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code:06d}"


def verify_totp(secret: str, code: str, last_step: int | None,
                now: float | None = None) -> int | None:
    """Return the matched time step (to store, so a code can't be reused), or None.
    Accepts one step of clock drift either side."""
    code = code.strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return None
    current = int((time.time() if now is None else now) // STEP)
    for step in (current - 1, current, current + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(totp_at(secret, step), code):
            return step
    return None


def totp_uri(secret: str, email: str, issuer: str = "Fund Manager Platform") -> str:
    return (f"otpauth://totp/{quote(issuer)}:{quote(email)}?secret={secret}"
            f"&issuer={quote(issuer)}&digits=6&period={STEP}")


# ------------------------------------------------------------------ opaque tokens
def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """Only the hash of a session token is stored, so a database leak gives no live sessions."""
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ broker tokens at rest
class TokenCipher:
    def __init__(self, key: str):
        if not key:
            raise RuntimeError("FMP_TOKEN_ENC_KEY is not set; see .env.example")
        self._f = Fernet(key.encode())

    def encrypt(self, plain: str) -> str:
        return self._f.encrypt(plain.encode()).decode()

    def decrypt(self, enc: str) -> str:
        try:
            return self._f.decrypt(enc.encode()).decode()
        except InvalidToken as e:
            raise RuntimeError("broker token cannot be decrypted with the current key") from e
