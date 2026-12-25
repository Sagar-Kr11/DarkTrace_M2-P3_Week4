from typing import Any

from backend.services.url_normalization import normalize_url
from backend.storage import RecordStore


MAX_RECORD_BYTES = 1_000_000


def process_record(
    store: RecordStore,
    payload: Any,
    strip_tracking_params: bool = True,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return store.record_rejection(
            payload,
            ["Record must be a JSON object"],
        )

    source_value = payload.get("source_id") or payload.get("source")
    source_id = source_value.strip() if isinstance(source_value, str) else None
    url_value = payload.get("url")
    url = url_value.strip() if isinstance(url_value, str) else None
    errors = []

    if not source_id:
        errors.append("source_id (or source) must be a non-empty string")
    if not url:
        errors.append("url must be a non-empty string")

    normalized_url = None
    if url:
        try:
            normalized_url = normalize_url(
                url, strip_tracking_params=strip_tracking_params
            )
        except ValueError as exc:
            errors.append(str(exc))

    try:
        encoded_payload = RecordStore._to_json(payload).encode("utf-8")
    except (TypeError, ValueError):
        errors.append("Record must contain valid JSON values")
    else:
        if len(encoded_payload) > MAX_RECORD_BYTES:
            errors.append(
                f"Record exceeds the {MAX_RECORD_BYTES:,}-byte record limit"
            )

    if errors:
        return store.record_rejection(payload, errors, source_id, url)

    return store.record_valid(payload, source_id, url, normalized_url)
