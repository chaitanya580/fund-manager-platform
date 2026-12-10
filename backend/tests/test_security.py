import base64

from app.security import (TokenCipher, hash_password, totp_at, verify_password, verify_totp)


def test_password_roundtrip():
    h = hash_password("correct horse battery")
    assert h.startswith("scrypt$16384$8$1$") and len(h) == 114
    assert verify_password("correct horse battery", h)
    assert not verify_password("wrong", h)
    assert not verify_password("x", "garbage")


def test_totp_rfc6238_vector():
    # RFC 6238 appendix B, SHA-1 seed "12345678901234567890", T=59s -> 94287082 (8 digits).
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp_at(secret, 59 // 30) == "287082"


def test_totp_replay_and_drift():
    secret = base64.b32encode(b"12345678901234567890").decode()
    now = 1_000_000_000.0
    step = int(now // 30)
    assert verify_totp(secret, totp_at(secret, step - 1), None, now) == step - 1
    assert verify_totp(secret, totp_at(secret, step), step, now) is None  # reused
    assert verify_totp(secret, totp_at(secret, step - 3), None, now) is None  # too old
    assert verify_totp(secret, "abc", None, now) is None


def test_token_cipher():
    from cryptography.fernet import Fernet
    c = TokenCipher(Fernet.generate_key().decode())
    assert c.decrypt(c.encrypt("tok")) == "tok"
