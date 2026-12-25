import pytest

from app.data import seed


@pytest.fixture(scope="session", autouse=True)
def sample_store():
    """Load Sample Store's made-up data once for the whole test run."""
    seed.main()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.auth import login_limiter, question_limiter
    from app.main import app

    login_limiter.reset()
    question_limiter.reset()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def login(client, username="demo", password="demo1234") -> dict:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture
def demo(client):
    return login(client)


@pytest.fixture
def admin(client):
    return login(client, "admin", "admin1234")
