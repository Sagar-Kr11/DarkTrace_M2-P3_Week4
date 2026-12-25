# Quality Gateway Architecture

## Scope and stack

This is a gateway-focused slice of the DarkTrace pipeline, not a copy of the broader reference repository.
It uses:

- **Python 3.11+ / FastAPI** for the API and processing boundary.
- **SQLite** for the local record store and URL index.
- **HTML, CSS, and vanilla JavaScript** for a same-origin dashboard.
- **pytest / FastAPI TestClient** for focused component and API tests.

The gateway processes records sent by upstream producers. It does not crawl, authenticate users, decide
whether content is malicious, or push data into an external downstream service.

## Context diagram

```mermaid
flowchart LR
    REG[Pod 1 Registry] --> Q[Pod 2 Queue]
    Q --> C[Pod 2 Crawler]
    C --> X[Pod 4 Extraction]
    X -->|structured record| GW[Quality Gateway]
    GW -->|UNIQUE / DUPLICATE / REJECTED| NEXT[Downstream validation]
    GW --> DASH[Local dashboard]
```

The upstream and downstream pods are external integration boundaries in this repository. The synthetic
integration script simulates incoming records; it does not run a crawler or send data beyond localhost.

## Component diagram

```mermaid
flowchart TB
    subgraph Browser
        FILE[JSON / JSONL file]
        UI[ui/index.html + app.js + styles.css]
        FILE --> UI
    end

    subgraph API service
        ROUTES[backend/main.py<br/>FastAPI routes and app lifecycle]
        PROC[backend/processing.py<br/>field validation and orchestration]
        NORMAL[backend/services/url_normalization.py<br/>canonical URL]
        STORE[backend/storage.py<br/>SQLite and JSONL audit]
        ROUTES --> PROC
        PROC --> NORMAL
        PROC --> STORE
    end

    subgraph Local persistence
        RECORDS[(records)]
        INDEX[(url_index)]
        EVENTS[(duplicate_events)]
        REJECTED[(rejected_records)]
        AUDIT[submitted_records.jsonl]
    end

    UI <-->|same-origin HTTP| ROUTES
    STORE --> RECORDS
    STORE --> INDEX
    STORE --> EVENTS
    STORE --> REJECTED
    STORE --> AUDIT
```

## Processing path

```mermaid
flowchart TD
    A[Receive JSON object] --> B{Object with source and URL?}
    B -->|No| R[Persist rejection]
    B -->|Yes| C[Normalize URL]
    C -->|Invalid HTTP(S) URL| R
    C -->|Canonical URL| D[Begin SQLite write transaction]
    D --> E{Canonical URL indexed?}
    E -->|No| U[Insert valid record]
    U --> U2[Insert URL index row]
    U2 --> UNIQUE[Return UNIQUE]
    E -->|Yes| DUP[Insert record and duplicate event]
    DUP --> TS[Update last-seen timestamp]
    TS --> DUPR[Return DUPLICATE]
    R --> REJECTR[Return REJECTED with field errors]
    UNIQUE --> J[Append JSONL audit]
    DUPR --> J
    REJECTR --> J
    J --> DONE[Return result; audit failure is a warning]
```

Batch processing accepts up to 500 items and processes each item independently. Each valid item uses a
SQLite `BEGIN IMMEDIATE` transaction around the URL-index check and inserts, so concurrent requests cannot
both claim the same canonical URL as unique. The transaction commits before the JSONL append; if the audit
write fails, the stored record remains successful and the response includes a warning.

## URL normalization rules

`backend/services/url_normalization.py` implements deterministic canonicalization for HTTP and HTTPS URLs:

1. Trim whitespace; reject missing hosts, unsupported schemes, malformed ports, and embedded credentials.
2. Lowercase the scheme and host; remove a trailing host dot and default port.
3. Encode IDN hostnames with IDNA and retain IPv6 brackets.
4. Use `/` for an empty path and remove one trailing slash from non-root paths.
5. Decode percent-encoded unreserved path characters and uppercase other escape hex.
6. Strip fragments.
7. Parse and sort query key/value pairs; omit empty query strings.
8. Remove common `utm_*` and click-tracking parameters by default. The behavior is configurable by
   `QUALITY_GATEWAY_STRIP_TRACKING_PARAMS`.

Path case and non-trailing path segments are preserved. Exact normalized URL equality is the only
deduplication rule; equivalent content at different URLs is not detected.

## Data model

| Table / file | Responsibility |
|---|---|
| `records` | One row per valid submission, including duplicate submissions and original record JSON |
| `url_index` | One row per canonical URL, pointing to its first/unique record and tracking first/last seen |
| `duplicate_events` | Links each duplicate submission to its first-seen canonical record |
| `rejected_records` | Stores invalid input, available source/URL fields, validation errors, and processing time |
| `submitted_records.jsonl` | Append-only processing audit containing request result and submitted record |

The unique record is inserted before its `url_index` entry to satisfy the foreign key. Duplicate records
remain in `records`, so valid-record metrics include both unique and duplicate submissions. Rejections never
create URL-index rows. Synthetic fixtures are stored separately and are not written by the service.

## API boundary

| Route | Behavior |
|---|---|
| `GET /health` | API liveness |
| `POST /api/v1/records/process` | Validate, normalize, persist, and classify one record |
| `POST /api/v1/records/process/batch` | Per-item processing and batch summary |
| `GET /api/v1/records` | Paginated accepted or rejected record listing |
| `GET /api/v1/records/{record_id}` | Fetch a valid or rejected submission |
| `GET /api/v1/records/export` | JSON / JSONL export |
| `POST /api/v1/dedup/check` | Read-only canonical URL check |
| `GET /api/v1/dedup/duplicates` | Paginated duplicate relationships |
| `GET /api/v1/metrics` | Counts, rates, and top duplicate URLs |
| `GET /docs`, `GET /openapi.json` | FastAPI-generated API documentation |

The `source_id` property is also accepted under the upstream interface's `source` name. Record payloads
are retained as supplied; normalized values and processing outcomes are returned separately.

## Metrics

- `valid_records = unique_records + duplicate_records`
- `duplicate_rate_percent = duplicate_records / valid_records * 100`
- `unique_rate_percent = unique_records / valid_records * 100`
- `total_received = valid_records + rejected_records`
- `rejection_rate = rejected_records / total_received`

Per-batch rates and `total_received` are computed from that batch. The metrics endpoint computes rates over all
stored submissions. Empty denominators produce zero rates. Duplicate hotspots count duplicate events by
normalized URL; they do not express maliciousness or semantic similarity.

## UI and local deployment

FastAPI serves the dashboard and `/static` assets, keeping the browser and API on one origin. The UI accepts
JSON arrays, `{ "records": [...] }`, one JSON record, and JSONL files; it previews up to three records and
sends batches of at most 500. It renders gateway outputs and metrics returned by the backend, not simulated
threat activity.

PowerShell starts the service with `scripts/run_all.ps1`; the shell launcher is `scripts/run_all.sh`.
Both bind to `127.0.0.1`. The default runtime files live in `data/`, which is ignored by Git.

## Security and operating boundary

This is a local development implementation, **not a production service**. It has no sign-in, role checks,
source authorization, rate limiting, database migrations, retention enforcement, or remote-worker isolation.
Do not expose the listener to a network or submit live-source data. The reference project's authorization,
controlled egress, immutable evidence store, and audit protections are useful future design inputs, not
implemented gateway guarantees.

Request batches are limited to 500 records, request bodies to 10,000,000 bytes, and individual records to
1,000,000 serialized bytes. Audit storage is append-only by application behavior, not tamper-proof or WORM
protected.

## Remaining integration work

- Agree on a versioned producer/consumer record contract and idempotency behavior.
- Add a retryable downstream delivery adapter if API response handoff is insufficient.
- Add authentication and source authorization before remote or live-source use.
- Add database migrations, retention, backup/restore, and production database operations.
- Expand CI with lint/load tests, performance targets, monitoring, and deployment acceptance criteria.

Crawler scheduling, Tor/I2P egress, threat alerts, cases, actor graphs, and SIEM/STIX/TAXII integrations
remain outside this repository's Quality Gateway slice.
