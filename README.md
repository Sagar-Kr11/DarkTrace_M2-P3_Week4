# DarkTrace Quality Gateway

The Quality Gateway is a focused Module 2 / Pod 3 service in the DarkTrace pipeline. It accepts structured
records from upstream producers, validates required fields, canonicalizes URLs, detects exact URL duplicates,
retains rejected submissions, and exposes records, exports, and metrics for downstream consumers.

This project takes architectural cues from the reference `DeeeeJayy/Darktrace` repository: a Python API,
JavaScript browser interface, and explicit pipeline boundaries. It intentionally does **not** reproduce the
reference's crawler, authentication system, threat-intelligence dashboard, or investigation platform.
The gateway accepts records; it does not fetch URLs or initiate collection.

## Architecture at a glance

```mermaid
flowchart LR
    P1[Pod 1 Registry] --> P2[Pod 2 Queue / Crawler]
    P2 --> P4[Pod 4 Extraction]
    P4 --> API[Python FastAPI]
    API --> V[Record Validation]
    V -->|invalid| R[(SQLite rejected_records)]
    V --> N[URL Normalization]
    N --> D[Exact URL Deduplication]
    D --> DB[(SQLite records / url_index)]
    D --> E[(duplicate_events)]
    API --> A[JSONL Audit]
    API <--> UI[HTML / CSS / JavaScript Dashboard]
    API --> M[Metrics and JSON / JSONL Export]
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for component boundaries, schema, flow, and current limitations.

## Implemented features

- Python 3.11+ API using FastAPI and SQLite.
- Single-record and bounded batch ingestion; accepts `source_id` or the pipeline's `source` field.
- Request bodies are limited to 10 MB, batches to 500 records, and serialized records to 1 MB.
- URL normalization for HTTP(S): lowercase scheme and host, IDN and IPv6 hosts, default ports, trailing
  slashes, fragments, sorted query parameters, percent escapes, and configurable tracking-parameter removal.
- Transactional exact URL deduplication with first-seen / last-seen timestamps and duplicate relationships.
- Persistent rejected records; invalid inputs do not enter the URL index.
- JSONL audit append for accepted and rejected submissions. Audit-write failures are returned as warnings
  without failing record processing.
- Filterable record listing, record lookup, JSON / JSONL export, duplicate lookup, and metrics.
- Local HTML/CSS/JavaScript dashboard with JSON and JSONL file preview and batch upload.
- Synthetic fixture and local integration script; fixtures are never modified by the service.

URL-level deduplication is the only similarity check. The gateway does not implement content hashing,
SimHash, MinHash, semantic matching, threat classification, or crawling.

## Requirements and local run

Requires Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
.\scripts\run_all.ps1
```

Open the dashboard at [http://127.0.0.1:8001](http://127.0.0.1:8001) or the interactive API docs at
[http://127.0.0.1:8001/docs](http://127.0.0.1:8001/docs). The server binds to localhost. Do not expose it
to a network: authentication, user authorization, and source authorization are not implemented.

On Linux or macOS, run `python -m pip install -r backend/requirements.txt` followed by
`sh scripts/run_all.sh`. The `QUALITY_GATEWAY_API_PORT` variable changes the launch port.

To submit synthetic records through the local API:

```powershell
python integration_demo\send_sample.py
```

The script reads `dummy_data\sample_records.json` and posts it only to the local gateway. The sample contains
two equivalent URLs, a second unique URL, and an invalid record.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness check |
| `POST` | `/api/v1/records/process` | Process one JSON object |
| `POST` | `/api/v1/records/process/batch` | Process an array or `{ "records": [...] }`, up to 500 items |
| `GET` | `/api/v1/records` | List and filter accepted or rejected records |
| `GET` | `/api/v1/records/{record_id}` | Retrieve one accepted or rejected record |
| `GET` | `/api/v1/records/export?format=json\|jsonl` | Export records |
| `POST` | `/api/v1/dedup/check` | Check whether a URL is already indexed (no write) |
| `GET` | `/api/v1/dedup/duplicates` | List duplicate relationships |
| `GET` | `/api/v1/metrics` | Read aggregate metrics and duplicate hotspots |
| `GET` | `/docs` | FastAPI interactive documentation |
| `GET` | `/openapi.json` | OpenAPI schema |

The list endpoint supports `limit`, `offset`, `source_id`, `dedup_status`, and
`validation_status=valid|invalid`. Batch items are isolated: one invalid item does not reject its neighbors.

## Storage and configuration

The local SQLite store creates four tables: `records`, `url_index`, `duplicate_events`, and
`rejected_records`. Runtime files default to:

- `data\quality_gateway.sqlite3`
- `data\submitted_records.jsonl`

Override paths using `QUALITY_GATEWAY_DATA_DIR`, `QUALITY_GATEWAY_DB`, or
`QUALITY_GATEWAY_SUBMISSIONS_FILE`. Set `QUALITY_GATEWAY_STRIP_TRACKING_PARAMS=false` to retain common
tracking query parameters. Runtime database, WAL, and audit files are excluded from Git.

Metrics use consistent definitions:

- `duplicate_rate_percent = duplicate records / valid records * 100`
- `unique_rate_percent = unique records / valid records * 100`
- `rejection_rate = rejected records / total received`
- `total_received = valid records + rejected records`

Batch rates and `total_received` use the current batch as their denominator; `/api/v1/metrics` uses all
stored submissions.
Duplicate hotspots rank normalized URLs by duplicate record count. A hotspot is not a threat or content
similarity signal.

## Tests

```powershell
python -m pytest
```

The tests cover URL canonicalization, rejection, exact deduplication, metrics, exports, API responses,
and the dashboard route. The fixture and tests do not access external websites.
GitHub Actions runs this suite on Python 3.11 and 3.12 for pushes and pull requests.

## Gaps and deliberate exclusions

The larger reference project includes crawler scheduling, authorized-source workflows, Tor/I2P egress,
authentication/RBAC/MFA, evidence custody, alert and case management, graph/search databases, and
SIEM/STIX/TAXII integrations. Those are not gateway requirements and are not implemented here. If this
service later accepts remote or live-source traffic, add source authorization, authentication, deployment
isolation, operational database migrations, retention controls, monitoring, and acceptance evidence first.

The crawler producer, downstream delivery/retry contract, production database, deployment topology, and
security/performance targets remain integration decisions. See the tracked gaps in [ARCHITECTURE.md](ARCHITECTURE.md).
