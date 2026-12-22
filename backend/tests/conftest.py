import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.delenv("AI_API_URL", raising=False)
    monkeypatch.delenv("AI_PROVIDER", raising=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def ids(client):
    return {i["number"]: i["id"] for i in client.get("/api/invoices").json()}
