# tests/conftest.py
import os
from dotenv import load_dotenv
load_dotenv()
TEST_URL = os.getenv('TEST_DATABASE_URL')
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from uuid import uuid4, UUID                    # noqa: E402
import pytest                               # noqa: E402
from fastapi.testclient import TestClient   # noqa: E402

from app.app import app  # noqa: E402  (adjust imports)
from app.security.OAuth2 import get_current_user, CurrentUser
from app.db import Base, get_db
from app.models.users import User

@pytest.fixture(scope="session")
def engine():
    engine = create_engine(TEST_URL)
    assert engine.url.database.endswith("_test"), "refusing to run against a non-test DB"
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()

@pytest.fixture
def db(engine):
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, autoflush=False, join_transaction_mode='create_savepoint')
    yield session
    session.close()
    outer.rollback()
    connection.close()

@pytest.fixture
def client(db):
    def override_get_db():
        yield db
    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()   # runs after every test, pass or fail


@pytest.fixture
def user(db):
    user = User(user_id=uuid4(), name="Test User", email="user@example.com", password="hashedpassword", pfp="test.png")
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def current_user(user):
    return CurrentUser({"sub": str(user.user_id), "scopes": ["user"], "jti": "test-jti"})


@pytest.fixture
def auth_client(client, current_user):
    app.dependency_overrides[get_current_user] = lambda: current_user
    return client

@pytest.fixture
def make_user(db):
    def _make_user(**overrides):   # inner
        user = User(user_id=uuid4(),
            name=overrides.get("name", "Test User"),
            email=overrides.get("email", f"{uuid4()}@example.com"),
            password="hashedpassword",
            pfp="test.png",)
        db.add(user)
        db.flush()
        return user
    return _make_user    