import pytest
from fastapi.testclient import TestClient

from server.main import app


@pytest.fixture
def client():
    return TestClient(app, base_url="http://localhost")


def test_analyze_compare_and_terraform(client, raw):
    a, b = raw("lean"), raw("three-tier")
    analysis = client.post("/api/analyze", json=a).json()
    assert set(analysis) == {"cost", "network", "security"}
    assert client.post("/api/compare", json={"a": a, "b": b}).json()["monthly_delta"] > 0
    assert "main.tf" in client.post("/api/terraform", json=a).json()["files"]


def test_bad_design_is_a_422_with_a_reason(client):
    response = client.post("/api/analyze", json={"region": "mars", "nodes": []})
    assert (response.status_code, response.json()) == (422, {"detail": "Unknown region"})
    assert client.post("/api/compare", json={"a": 1}).status_code == 422


def test_limits(client):
    assert client.post("/api/analyze", content=b" " * 1_000_001).status_code == 413
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400
