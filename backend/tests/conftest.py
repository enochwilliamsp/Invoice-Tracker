import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    for name in ("ADAPTION_API_KEY", "AI_API_URL", "AI_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def ids(client):
    return {i["number"]: i["id"] for i in client.get("/api/invoices").json()}
