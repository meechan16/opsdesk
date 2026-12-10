# Data access, sync, retention and scale (Problem 6)

The brief's pain: exports capped around 3K rows when commitments are closer to 50K, no
realtime sync, API step-up charges, and archival billed as an add-on. This is how OpsDesk
handles each one in the demo, and how the same design scales.

## What ships in the demo

| Need | Endpoint / feature | Notes |
|---|---|---|
| Uncapped export | `GET /api/v1/tickets/export?as=csv\|jsonl&<any list filter>` | Streams every matching row with a server-side iterator in 2,000-row chunks, so memory stays flat at 300 or 500,000 rows. No row cap. Role-scoped (agencies only get their own tickets). Every export is written to the audit log with its row count and filters. UI: **Export CSV** on Tickets (current filters) and **Export all** on Insights (includes archived). |
| Near-realtime sync | `GET /api/v1/tickets/changes?cursor=<opaque>&limit=1000` | Keyset feed ordered by `(updated_at, id)`. Poll every few seconds and pass back `next_cursor`. Resumable and loss-free (ties on the same timestamp are handled by the id tiebreak). Staff only. |
| Push sync | Webhooks: `ticket.created`, `ticket.updated` | Fired from the audit log, so every state change (status, assignment, escalation, notes, conversations, CSAT) produces an event. HMAC-SHA256 signature over `timestamp.body`, `X-OpsDesk-Delivery` idempotency key, delivery log with retry, Celery retries with backoff, SSRF guard against private/loopback targets. |
| Live dashboards | React Query polling (dashboard 20–30 s, SLA monitor 60 s, portal 20 s) | Good enough at demo scale; see "Scaling" for websockets. |
| API limits | None beyond abuse protection | Login, AI and portal endpoints are rate-limited per client. Ticket reads/updates are not metered. |
| Durable storage | PostgreSQL 16 (Docker) | Tickets, links, notes, conversations, recipients, escalations, CSAT, webhooks and the audit log all persist. Refresh never wipes the queue. |

## Retention and archival stance

* **Live**: every ticket that is not CLOSED, plus CLOSED tickets inside the retention window.
* **Archived**: CLOSED tickets whose resolution is older than `retention.archive_after_days`
  (default **90**, editable by the Operations Lead in Settings, or `ARCHIVE_AFTER_DAYS`).
  A daily Celery beat job sets `archived_at`; the Lead can also run it from Settings.
* Archived tickets **are never deleted**. They leave live queues and dashboards, but stay
  searchable (`?archived=true`, the **Archived** tab), linkable (the TBOH linked-case view
  always includes them), and exportable (`include_archived=true`).
* The audit log is append-only and is not archived in the demo.
* No personal data beyond agency contact emails and guest names typed into tickets is stored.
  All demo data is synthetic.

## Scaling toward large extracts and realtime (beyond the demo)

| Volume | Approach |
|---|---|
| ≤ 1M tickets | Current design. Streamed export and the keyset change feed already avoid OFFSET scans; add a composite index on `(updated_at, id)` and run exports against a read replica. |
| Large scheduled extracts (50K–10M rows) | Make export asynchronous: a Celery task writes gzipped CSV/Parquet to object storage (S3/GCS) and returns a signed URL. Same filters, same audit entry. |
| Warehouse / BI sync | Logical replication or Debezium CDC from Postgres into Kafka or directly into BigQuery/Snowflake. The webhook stream and change feed remain for lighter consumers. |
| Realtime UI | Swap polling for Django Channels (Redis channel layer) pushing the same events the webhooks emit, or Server-Sent Events from a small gateway. |
| Archive tier | Monthly job moves archived tickets older than N months to Parquet partitions in object storage (cheap, queryable with DuckDB/Athena) and keeps a stub row for linkage. |
| Hot paths | Partition `audit_activitylog` and `tickets_ticket` by month once they pass ~50M rows. |

None of this needs a per-seat add-on or a paid API tier: it is ordinary Postgres, Redis,
object storage and open-source tooling.
