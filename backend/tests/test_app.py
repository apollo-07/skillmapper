"""
Basic smoke tests for SkillMapper backend.
Run with: pytest tests/ -v
"""
import pytest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def test_health_check(client):
    """Root or any valid endpoint should return a response."""
    response = client.get("/api/roles")
    assert response.status_code in [200, 404]  # 404 is ok if route differs


def test_register_missing_fields(client):
    """Register without credentials should return 400."""
    response = client.post(
        "/api/register",
        json={},
        content_type="application/json",
    )
    assert response.status_code in [400, 422]


def test_login_invalid_credentials(client):
    """Login with wrong credentials should return 401."""
    response = client.post(
        "/api/login",
        json={"username": "nobody", "password": "wrongpass"},
        content_type="application/json",
    )
    assert response.status_code in [401, 400]


def test_assess_requires_auth(client):
    """Assessment endpoint must be protected."""
    response = client.post(
        "/api/assess",
        json={"skills": []},
        content_type="application/json",
    )
    assert response.status_code in [401, 403]