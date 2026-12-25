# DarkTrace Quality Gateway Architecture

## 1. Scope

This architecture describes the Quality Gateway represented by the current README and provides a gap-aware
implementation target. It does not claim that the components below are currently implemented.

The current repository has one file: `README.md`. The architecture therefore separates intended behavior
from missing implementation and should be used as a build plan rather than a description of deployed services.

## 2. System context

The Quality Gateway is part of a multi-pod data pipeline:

```mermaid
flowchart LR
    P1[Pod 1 Registry] --> P2Q[Pod 2 Queue]
    P2Q --> P2C[Pod 2 Crawler]
    P2C --> P4[Pod 4 Extraction]
    P4 --> GW[Quality Gateway]
    GW --> V[Downstream Validation]
    GW --> M[Metrics and Dashboard]
    GW --> D[Unique and Duplicate Results]
```

Inputs arrive as structured records. The gateway validates and normalizes them, deduplicates them by canonical
URL, stores audit and rejected-record data, and returns processing outcomes for downstream consumers.

## 3. Component architecture

```mermaid
flowchart TB
    subgraph Presentation
        UI[HTML/CSS/JavaScript UI]
    end

    subgraph Application
        API[FastAPI API]
        VAL[Validation Service]
        NORM[URL Normalization Service]
        DEDUP[Deduplication Service]
        MET[Metrics Service]
        EXP[Export Service]
    end

    subgraph Persistence
        DB[(SQLite or selected database)]
        IDX[(URL index)]
        AUDIT[(Rejected records and JSONL audit)]
    end

    subgraph External and test assets
        UP[Upstream records]
        DS[Downstream validation]
        FIX[Dummy fixtures]
        TEST[Test suite]
    end

    UI --> API
    UP --> API
    API --> VAL
    VAL --> NORM
    NORM --> DEDUP
    DEDUP --> DB
    DEDUP --> IDX
    VAL --> AUDIT
    API --> MET
    API --> EXP
    DEDUP --> DS
    FIX --> TEST
    TEST --> API
```

### 3.1 API layer

The API should own request parsing, response schemas, status codes, traceability, and endpoint routing.
It should not own URL normalization or duplicate policy directly.

Suggested endpoints:

- health and OpenAPI;
- single and batch record processing;
- record retrieval and filtering;
- JSON/JSONL export;
- duplicate lookup and relationship retrieval; and
- metrics aggregation.

### 3.2 Validation service

Validation should return structured field-level errors and retain invalid submissions.
Invalid records must never create a URL-index entry.

Validation needs explicit rules for required fields, source identity, record ID semantics, URL validity,
timestamps, and batch size limits.

### 3.3 URL normalization service

Normalization should be deterministic and independent of storage:

1. trim whitespace;
2. validate scheme and host;
3. lowercase scheme and host;
4. remove default ports and trailing host dots;
5. preserve bracketed IPv6 hosts;
6. punycode internationalized hostnames;
7. normalize path and trailing slash behavior;
8. strip fragments;
9. sort and encode query parameters;
10. remove empty queries where configured;
11. strip tracking parameters when configured; and
12. decode unreserved percent escapes and uppercase remaining escape hex.

The normalized URL should be stored separately from the original URL.

### 3.4 Deduplication service

The initial scope is exact canonical-URL deduplication. It should atomically check and insert a canonical
URL and return one of:

- `UNIQUE`: first seen canonical URL;
- `DUPLICATE`: canonical URL already exists; and
- `REJECTED`: invalid or incomplete record.

The service should support first-seen and last-seen timestamps and duplicate relationship records.

Content hashing, SimHash, MinHash, and semantic duplicate detection are explicitly outside the Week 3 scope.

### 3.5 Persistence

The README describes a SQLite default with these tables:

| Table | Purpose |
|---|---|
| `records` | Canonical record data and processing status |
| `url_index` | First-seen canonical URL lookup |
| `duplicate_events` | Duplicate relationships and timestamps |
| `rejected_records` | Invalid submissions with validation errors |

`data/submitted_records.jsonl` is an append-only processing audit intended for accepted and processed
submission records. Audit-write failures should be warnings rather than processing failures.

The production database choice, migration tool, and transactional concurrency policy remain to be defined.

### 3.6 Metrics

Metrics must use the same denominators for batch summaries and API responses:

- valid records are the denominator for unique and duplicate rates;
- total received includes valid stored records and rejected records;
- duplicate hotspots rank normalized URLs by duplicate record count;
- duplicate hotspots do not imply maliciousness or content similarity.

### 3.7 UI

The UI can remain framework-free, as currently described. It should:

- preview uploaded JSON or JSONL data;
- submit batches in bounded chunks;
- display validation, unique, duplicate, and rejected counts;
- query metrics and record views through the API; and
- avoid duplicating backend validation or normalization logic.

The UI is not a source of truth.

## 4. Processing flows

### 4.1 Single record

```mermaid
flowchart TD
    A[Receive record] --> B[Validate]
    B -->|Invalid| C[Store rejected record]
    C --> D[Return 4xx or validation payload]
    B -->|Valid| E[Normalize URL]
    E --> F[Check canonical URL index]
    F -->|Not present| G[Insert record and index]
    G --> H[Return UNIQUE]
    F -->|Present| I[Insert duplicate event]
    I --> J[Update last seen]
    J --> K[Return DUPLICATE]
```

### 4.2 Batch

Batches should be processed independently, so invalid records do not invalidate an entire batch.
Each item should receive a stable item index and result.

For a canonical URL repeated inside the same batch, the first item is `UNIQUE` and subsequent items are
`DUPLICATE`.

## 5. Data contract

The record contract needs to define at minimum:

- upstream source identifier;
- record identifier;
- original URL;
- normalized URL;
- extraction timestamp or source timestamp;
- validation status;
- deduplication status;
- first-seen timestamp;
- last-seen timestamp; and
- rejection details.

API schemas and database models should share one source of truth.

## 6. Deployment model

The immediate target is a local development deployment:

- FastAPI backend on a configurable localhost port;
- static UI served separately or through a local server;
- SQLite data and URL index;
- dummy-data files that remain read-only;
- JSONL audit data under a configurable data directory; and
- PowerShell and shell launch scripts.

The final deployment remains unspecified. It should be documented before adding Docker, PostgreSQL,
Redis/Celery, or external queue infrastructure.

## 7. Security boundaries

The Quality Gateway should enforce:

- input size limits and batch-size limits;
- strict URL parsing and host handling;
- parameterized database operations;
- no secrets in source or README files;
- configurable CORS policy;
- audit retention and access controls; and
- role-based access if this becomes part of the DarkTrace platform.

## 8. Reference-repository capabilities not in scope

The `DeeeeJayy/Darktrace` reference contains broader features that are missing from this repository:

- authorized source registry and two-person approval;
- bounded crawler scheduling and Tor/I2P egress controls;
- exact and near-duplicate crawler quality stages;
- crawler checkpoint, retry, DLQ, and health handling;
- PostgreSQL/MongoDB or Redis-backed operational stores;
- evidence object storage and custody;
- RBAC, MFA, audit-chain verification, cases, indicators, actor graphs, and reports;
- SIEM/STIX/TAXII dissemination;
- OpenSearch/Elasticsearch and Neo4j integrations; and
- deployment, benchmark, and acceptance evidence.

These should be added only if the project is expanded beyond the Week 3 Quality Gateway objective.

## 9. Implementation priorities

1. Add a backend entry point, record and dedup domain modules, and database schema.
2. Implement and test normalization and exact URL deduplication.
3. Add single, batch, export, lookup, and metrics endpoints.
4. Add rejected-record and JSONL audit persistence.
5. Build the static UI against those endpoints.
6. Add dummy data and an integration simulation.
7. Add unit, API, database, integration, and end-to-end tests.
8. Add launch scripts, dependency manifests, environment examples, Docker, and CI.
9. Compare benchmark and acceptance evidence before claiming production readiness.
