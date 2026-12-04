# tests/conftest.py
import os

# Must run before any `app` import: the engine is built at import time from this var.
# load_dotenv() does not override variables that are already set.
# This DB doesn't exist yet (next step). That's intentional: tests must never reach dev.
# os.environ["DATABASE_URL1"] = "postgresql+psycopg2://postgres:postgres@localhost:5433/spliits_test"

from uuid import uuid4                      # noqa: E402
import pytest                               # noqa: E402
from fastapi.testclient import TestClient   # noqa: E402

from app.app import app  # noqa: E402  (adjust imports)
from app.security.OAuth2 import get_current_user, CurrentUser

@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()   # runs after every test, pass or fail


@pytest.fixture
def current_user():
    return CurrentUser({"sub": str(uuid4()), "scopes": ["user"], "jti": "test-jti"})


@pytest.fixture
def auth_client(client, current_user):
    app.dependency_overrides[get_current_user] = lambda: current_user
    return client