import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.processing import process_record
from backend.services.url_normalization import normalize_url
from backend.storage import RecordStore


ROOT = Path(__file__).resolve().parents[1]
UI_DIR = ROOT / "ui"
MAX_BATCH_SIZE = 500
MAX_REQUEST_BYTES = 10_000_000


class RequestSizeLimitMiddleware:
    def __init__(self, app, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        content_length = next(
            (
                value.decode("latin-1")
                for name, value in scope.get("headers", [])
                if name.lower() == b"content-length"
            ),
            None,
        )
        if content_length and content_length.isdigit() and int(content_length) > self.max_bytes:
            await JSONResponse(
                status_code=413,
                content={"detail": "Request body exceeds the 10,000,000-byte limit"},
            )(scope, receive, send)
            return

        chunks = []
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > self.max_bytes:
                await JSONResponse(
                    status_code=413,
                    content={"detail": "Request body exceeds the 10,000,000-byte limit"},
                )(scope, receive, send)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break

        body = b"".join(chunks)
        first_message = True

        async def replay_body():
            nonlocal first_message
            if first_message:
                first_message = False
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay_body, send)


def create_app(store: RecordStore | None = None) -> FastAPI:
    record_store = store or RecordStore()
    strip_tracking = os.environ.get("QUALITY_GATEWAY_STRIP_TRACKING_PARAMS", "true").lower() not in {
        "0",
        "false",
        "no",
    }

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        record_store.initialize()
        yield

    application = FastAPI(
        title="DarkTrace Quality Gateway",
        version="1.0.0",
        description="Validates records and deduplicates them by normalized URL.",
        lifespan=lifespan,
    )
    application.add_middleware(
        RequestSizeLimitMiddleware, max_bytes=MAX_REQUEST_BYTES
    )
    application.state.record_store = record_store
    application.mount("/static", StaticFiles(directory=UI_DIR), name="static")

    @application.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(UI_DIR / "index.html")

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.post("/api/v1/records/process")
    def process_one(payload: Any = Body(...)) -> dict[str, Any]:
        return process_record(record_store, payload, strip_tracking)

    @application.post("/api/v1/records/process/batch")
    def process_batch(payload: Any = Body(...)) -> dict[str, Any]:
        if isinstance(payload, list):
            records = payload
        elif isinstance(payload, dict) and isinstance(payload.get("records"), list):
            records = payload["records"]
        else:
            raise HTTPException(
                status_code=422,
                detail="Expected a JSON array or an object containing a records array",
            )
        if len(records) > MAX_BATCH_SIZE:
            raise HTTPException(
                status_code=413,
                detail=f"Batch exceeds the maximum of {MAX_BATCH_SIZE} records",
            )

        results = [
            process_record(record_store, item, strip_tracking) for item in records
        ]
        valid_count = sum(
            result["validation_status"] == "valid" for result in results
        )
        duplicate_count = sum(
            result["dedup_status"] == "DUPLICATE" for result in results
        )
        unique_count = sum(
            result["dedup_status"] == "UNIQUE" for result in results
        )
        rejected_count = len(results) - valid_count
        return {
            "summary": {
                "received": len(results),
                "valid_records": valid_count,
                "unique_records": unique_count,
                "duplicate_records": duplicate_count,
                "rejected_records": rejected_count,
                "duplicate_rate_percent": round(
                    duplicate_count / valid_count * 100, 2
                )
                if valid_count
                else 0.0,
                "unique_rate_percent": round(unique_count / valid_count * 100, 2)
                if valid_count
                else 0.0,
                "rejection_rate": round(rejected_count / len(results), 4)
                if results
                else 0.0,
                "total_received": len(results),
            },
            "results": results,
        }

    @application.get("/api/v1/records")
    def list_records(
        limit: int = Query(default=100, ge=1, le=1000),
        offset: int = Query(default=0, ge=0),
        source_id: str | None = None,
        dedup_status: Literal["UNIQUE", "DUPLICATE", "unique", "duplicate"] | None = None,
        validation_status: Literal[
            "valid", "accepted", "invalid", "rejected"
        ] = "valid",
    ) -> dict[str, Any]:
        return {
            "records": record_store.get_records(
                limit,
                offset,
                source_id,
                dedup_status,
                validation_status,
            ),
            "limit": limit,
            "offset": offset,
        }

    @application.get("/api/v1/records/export")
    def export_records(
        format: Literal["json", "jsonl"] = "json",
        validation_status: Literal[
            "valid", "accepted", "invalid", "rejected"
        ] = "valid",
    ) -> Response:
        records = record_store.export_records(validation_status)
        if format == "jsonl":
            content = "".join(
                json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
                for record in records
            )
            return Response(
                content,
                media_type="application/x-ndjson",
                headers={"Content-Disposition": 'attachment; filename="records.jsonl"'},
            )
        return Response(
            json.dumps(records, ensure_ascii=False, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="records.json"'},
        )

    @application.get("/api/v1/records/{record_id}")
    def get_record(record_id: str) -> dict[str, Any]:
        result = record_store.get_record(record_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Record not found")
        return result

    @application.post("/api/v1/dedup/check")
    def check_duplicate(payload: Any = Body(...)) -> dict[str, Any]:
        if not isinstance(payload, dict) or not isinstance(payload.get("url"), str):
            raise HTTPException(status_code=422, detail="A URL string is required")
        try:
            normalized_url = normalize_url(
                payload["url"], strip_tracking_params=strip_tracking
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "url": payload["url"].strip(),
            "normalized_url": normalized_url,
            **record_store.check_url(normalized_url),
        }

    @application.get("/api/v1/dedup/duplicates")
    def list_duplicates(
        limit: int = Query(default=100, ge=1, le=1000),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        return {
            "duplicates": record_store.get_duplicates(limit, offset),
            "limit": limit,
            "offset": offset,
        }

    @application.get("/api/v1/metrics")
    def metrics() -> dict[str, Any]:
        return record_store.get_metrics()

    return application


app = create_app()
