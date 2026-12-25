# DarkTrace Quality Gateway

## Purpose

This repository currently contains a **Week 3 Quality Gateway design and README**, not a runnable implementation.
The stated objective is to receive structured records from several upstream sources, validate and normalize
them, deduplicate by canonical URL, retain rejected records, expose metrics, and send unique and duplicate
results onward to downstream validation and reporting.

The repository should not be confused with the fuller `DeeeeJayy/Darktrace` reference implementation.
That repository contains a major full-stack DarkTrace platform and a minor Flask dashboard. This checkout
contains only `README.md`; it has no source code, tests, configuration, scripts, dependencies, or data.

## Reference comparison

The reference repository was reviewed across all 262 tracked files, including the major platform,
standalone minor application, crawler pipeline, database schemas, frontend, Docker launchers, tests,
and project-readiness documentation.

| Area | Reference repository | This repository | Status |
|---|---|---|---|
| Quality Gateway pipeline | Quality and dedup stages inside M2 crawler | README describes validation, normalization, and URL deduplication | Missing implementation |
| Backend API | FastAPI with authentication, sources, jobs, metrics, and ingestion | API routes listed in README only | Missing |
| Frontend | React dashboard plus standalone demo and Flask UI | UI folder is described but absent | Missing |
| Crawler / collection | Authorized crawler, extraction, queue, scheduler, and health checks | No crawler or upstream simulation | Missing |
| Database | PostgreSQL/MongoDB major stack; SQLite minor app | No SQLite or schema files | Missing |
| Data and fixtures | Synthetic sources and demo records | No data or fixture files | Missing |
| Tests | Backend, frontend, crawler, integration, and Playwright coverage | No test files | Missing |
| Running scripts | PowerShell and shell launchers | No launcher scripts | Missing |
| Configuration | `.env` examples and application settings | No configuration or dependency manifest | Missing |
| Deployment | Docker Compose and container configuration | No container or deployment files | Missing |
| CI / quality gates | Crawler CI, linting, coverage, benchmarks | No workflow or quality configuration | Missing |
| Architecture documentation | Repository, major/minor, and readiness docs | README has an overview only | Added in this change |
| Security and authorization | RBAC, MFA groundwork, audit trails, approval gates | No implementation or policy files | Missing |
| Evidence and provenance | Response capture and immutable object storage | No evidence or provenance model | Missing |
| Alerting and investigation | Alert lifecycle, cases, actors, reports, exports | No implementation | Missing |

## Missing implementation backlog

### Core Quality Gateway

- Implement URL normalization and canonicalization for scheme, host, ports, fragments, paths, query values,
  tracking parameters, IDNs, and IPv6.
- Implement exact URL deduplication with first-seen and last-seen tracking.
- Implement validation for required fields and source identity.
- Retain invalid submissions in a rejected-record store or table.
- Append accepted processing attempts to an auditable JSONL submission log.
- Define and document duplicate relationship storage.
- Add batch processing in bounded chunks.
- Separate unique and duplicate results for downstream consumers.

### API

The README names these intended endpoints, but none exist in this checkout:

- `GET /health`
- `POST /api/v1/records/process`
- `POST /api/v1/records/process/batch`
- `GET /api/v1/records`
- `GET /api/v1/records/{record_id}`
- `GET /api/v1/records/export`
- `POST /api/v1/dedup/check`
- `GET /api/v1/dedup/duplicates`
- `GET /api/v1/metrics`
- `GET /docs`
- `GET /openapi.json`

### Reference features absent from this project

The broader DarkTrace reference implementation includes features this repository does not currently
represent:

- authenticated role-based access and administrator provisioning;
- source authorization, validity periods, two-person approval, and crawl-policy enforcement;
- bounded collection with a source registry and scheduled/incremental crawl jobs;
- content extraction, exact and near-duplicate detection, and SimHash;
- PostgreSQL, MongoDB, Redis/Celery, and immutable evidence-storage integrations;
- alerts, analyst dispositions, audit history, cases, indicators, actor investigation, and reporting;
- CI, linting, coverage thresholds, Docker deployment, observability, and backup/restore evidence;
- I2P/Tor governance and isolated, controlled egress; and
- accuracy, throughput, latency, availability, RPO, RTO, and security acceptance evidence.

These are reference features, not all required for the current Week 3 scope. The implementation backlog
above should take priority unless the project objective is deliberately expanded.

### DarkTrace-specific gap

The existing README also names future capabilities such as content hashing, SimHash, MinHash, and semantic
duplicate detection. This checkout does not contain those algorithms or benchmark evidence for them.

## Intended pipeline

```mermaid
flowchart LR
    A[Pod 1 Registry] --> B[Pod 2 Queue]
    B --> C[Pod 2 Crawler]
    C --> D[Pod 4 Extraction]
    D --> E[Quality Gateway]
    E --> F[Validation]
    F --> G[URL Normalization]
    G --> H[URL Deduplication]
    H --> I[UNIQUE / DUPLICATE]
    I --> J[Metrics and Dashboard]
```

```mermaid
sequenceDiagram
    participant U as Upstream
    participant A as API
    participant V as Validator
    participant N as Normalizer
    participant D as URL Index
    participant S as Storage

    U->>A: Submit record or batch
    A->>V: Validate required fields
    alt Invalid
        V->>S: Store rejected record
        S-->>A: Rejection result
    else Valid
        V->>N: Normalize canonical URL
        N->>D: Lookup canonical URL
        alt First seen
            D->>S: Store unique record
            S-->>A: UNIQUE
        else Already seen
            D->>S: Store duplicate relationship
            S-->>A: DUPLICATE
        end
    end
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the proposed component layout and implementation boundaries.

## Metrics

The intended metric formulas are:

- `duplicate_rate_percent = duplicate records / valid records * 100`
- `unique_rate_percent = unique records / valid records * 100`
- `rejection_rate = invalid records / total received`
- `total_received = stored records + rejected records`

Batch and `/api/v1/metrics` responses should use the same denominators.

## Repository status

**Implemented:** no application code is present; only a Week 3 project README is checked in.

**Documented:** Quality Gateway objective, URL normalization rules, database intent, API contract, UI flow,
metrics, dummy-data intent, testing intent, and integration demo.

**Missing:** all executable, data, test, configuration, and deployment assets required to run the system.

## Proposed local layout

```text
backend/
  main.py
  routes/
  services/
  models/
  tests/
ui/
  index.html
  app.js
  styles.css
dummy_data/
integration_demo/
scripts/
data/
config/
tests/
requirements.txt
```

This layout is a proposed target. It does not describe files that currently exist.

## Getting started

There is currently no runnable application. Once the implementation is added, document the supported
Python and Node.js versions, dependency installation, database initialization, environment variables,
backend startup, UI startup, test commands, and Docker option here.
