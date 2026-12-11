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


def test_any_secret_works_as_token_key():
    from cryptography.fernet import Fernet

    from app.security import TokenCipher
    real = Fernet.generate_key().decode()
    assert TokenCipher(real).decrypt(TokenCipher(real).encrypt("t")) == "t"
    host_generated = "q8Zr4kP0w-random-string-from-the-host"
    assert TokenCipher(host_generated).decrypt(TokenCipher(host_generated).encrypt("t")) == "t"


def test_postgres_url_uses_psycopg3():
    from app.config import Settings
    for url in ("postgres://u:p@h:5432/d", "postgresql://u:p@h:5432/d"):
        assert Settings(database_url=url).database_url == "postgresql+psycopg://u:p@h:5432/d"
    assert Settings(database_url="sqlite:///x.db").database_url == "sqlite:///x.db"


def test_seed_starting_password_must_be_changed(tmp_path):
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker

    from app.db import Base, make_engine
    from app.models import User
    from app.security import verify_password
    from app.seed import seed
    engine = make_engine(f"sqlite:///{tmp_path / 's.db'}")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
        creds = seed(db, starting={"fm@example.test": "my-chosen-password-1"})
        fm = db.scalar(select(User).where(User.email == "fm@example.test"))
        assert verify_password("my-chosen-password-1", fm.password_hash)
        assert fm.must_change_password
        assert creds["admin@example.test"] != "my-chosen-password-1"
