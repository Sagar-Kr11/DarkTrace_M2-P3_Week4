import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.storage import RecordStore


@pytest.fixture
def client(tmp_path):
    store = RecordStore(
        database_path=tmp_path / "quality_gateway.sqlite3",
        submissions_path=tmp_path / "submitted_records.jsonl",
    )
    with TestClient(create_app(store)) as test_client:
        yield test_client
