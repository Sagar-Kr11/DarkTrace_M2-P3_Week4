import json

from fastapi.testclient import TestClient

from backend.main import create_app
from backend.storage import RecordStore


def test_batch_processing_persists_unique_duplicate_and_rejected(client):
    response = client.post(
        "/api/v1/records/process/batch",
        json={
            "records": [
                {"source_id": "pod-1", "url": "https://Example.com/path/?utm_medium=x"},
                {"source": "pod-2", "url": "https://example.com/path"},
                {"source_id": "", "url": "not-a-url"},
            ]
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert [item["dedup_status"] for item in result["results"]] == [
        "UNIQUE",
        "DUPLICATE",
        "REJECTED",
    ]
    assert result["summary"]["unique_records"] == 1
    assert result["summary"]["duplicate_records"] == 1
    assert result["summary"]["rejected_records"] == 1

    metrics = client.get("/api/v1/metrics").json()
    assert metrics["total_received"] == 3
    assert metrics["duplicate_rate_percent"] == 50.0
    assert metrics["unique_rate_percent"] == 50.0
    assert metrics["rejection_rate"] == 0.3333
    rejected = client.get("/api/v1/records?validation_status=invalid").json()
    assert len(rejected["records"]) == 1
    assert rejected["records"][0]["dedup_status"] == "REJECTED"

    audit_path = client.app.state.record_store.submissions_path
    audit_rows = audit_path.read_text(encoding="utf-8").splitlines()
    assert len(audit_rows) == 3
    assert json.loads(audit_rows[1])["result"]["dedup_status"] == "DUPLICATE"


def test_duplicate_check_does_not_create_records(client):
    client.post(
        "/api/v1/records/process",
        json={"source_id": "demo", "url": "https://example.com/a"},
    )
    result = client.post(
        "/api/v1/dedup/check",
        json={"url": "https://EXAMPLE.com:443/a#fragment"},
    ).json()

    assert result["is_duplicate"] is True
    assert client.get("/api/v1/metrics").json()["total_received"] == 1


def test_rejected_record_listing_supports_pagination(client):
    client.post(
        "/api/v1/records/process/batch",
        json={"records": [{"url": "https://example.com/1"}, {"url": "ftp://example.com/2"}]},
    )

    result = client.get(
        "/api/v1/records?validation_status=rejected&limit=1&offset=1"
    ).json()
    assert len(result["records"]) == 1
    assert result["records"][0]["validation_status"] == "invalid"


def test_batch_limit_and_export_formats(client):
    oversized = client.post(
        "/api/v1/records/process/batch",
        json={"records": [{}] * 501},
    )
    assert oversized.status_code == 413

    client.post(
        "/api/v1/records/process",
        json={"source_id": "demo", "url": "https://example.com/export"},
    )
    response = client.get("/api/v1/records/export?format=jsonl")
    assert response.status_code == 200
    assert len(response.text.splitlines()) == 1


def test_request_body_and_individual_record_size_limits(client):
    oversized_request = client.post(
        "/api/v1/records/process/batch",
        content=b" " * 10_000_001,
        headers={"Content-Type": "application/json"},
    )
    assert oversized_request.status_code == 413

    oversized_record = client.post(
        "/api/v1/records/process",
        json={
            "source_id": "demo",
            "url": "https://example.com/large",
            "content": "x" * 1_000_001,
        },
    )
    assert oversized_record.status_code == 200
    assert oversized_record.json()["dedup_status"] == "REJECTED"


def test_api_serves_dashboard_and_health(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert "QUALITY GATEWAY" in client.get("/").text


def test_audit_write_failure_returns_warning_without_failing_processing(tmp_path):
    blocked_parent = tmp_path / "not-a-directory"
    blocked_parent.write_text("blocking file", encoding="utf-8")
    store = RecordStore(
        database_path=tmp_path / "store.sqlite3",
        submissions_path=blocked_parent / "submissions.jsonl",
    )

    with TestClient(create_app(store)) as client:
        response = client.post(
            "/api/v1/records/process",
            json={"source_id": "demo", "url": "https://example.com/audit-warning"},
        )

    assert response.status_code == 200
    assert response.json()["dedup_status"] == "UNIQUE"
    assert response.json()["warning"].startswith("Audit log write failed:")
