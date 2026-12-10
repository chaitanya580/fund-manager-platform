import os
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db import Base, get_db, make_engine
from app.main import create_app
from app.security import totp_at
from app.seed import seed

PW = "a-long-test-password"
# Set FMP_TEST_DATABASE_URL to an EMPTY PostgreSQL database to run the suite there; every test
# drops and recreates all tables in it.
TEST_DB = os.environ.get("FMP_TEST_DATABASE_URL")


@pytest.fixture
def db_factory(tmp_path):
    _secrets.clear()
    engine = make_engine(TEST_DB or f"sqlite:///{tmp_path / 't.db'}")
    if TEST_DB:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        seed(db, passwords={e: PW for e in ("admin@example.test", "fm@example.test", "fm2@example.test",
                                            "analyst@example.test", "client@example.test")})
    return factory


@pytest.fixture
def app(db_factory):
    app = create_app()

    def _db():
        with db_factory() as db:
            yield db

    app.dependency_overrides[get_db] = _db
    return app


_secrets: dict[str, str] = {}


def login(app, email, password=PW) -> TestClient:
    """Full login: password -> enrol/verify TOTP. Returns a client holding the session cookie."""
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    if "secret" in r.json():
        _secrets[email] = r.json()["secret"]
    secret = _secrets[email]
    step = int(time.time() // 30)
    for s in (step, step + 1):  # a code can only be used once; take the next if needed
        r = c.post("/api/auth/totp", json={"code": totp_at(secret, s)})
        if r.status_code == 200:
            return c
    raise AssertionError(r.text)


@pytest.fixture
def fm(app):
    return login(app, "fm@example.test")


@pytest.fixture
def admin(app):
    return login(app, "admin@example.test")


@pytest.fixture
def fm2(app):
    return login(app, "fm2@example.test")


@pytest.fixture
def analyst(app):
    return login(app, "analyst@example.test")
