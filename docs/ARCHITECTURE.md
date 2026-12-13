# OpsDesk architecture

## System diagram

```mermaid
flowchart LR
  subgraph Clients
    A[Ops agents / managers / lead<br/>React SPA]
    R[Agency requesters<br/>same SPA, agency-scoped]
    S[Suppliers / agency contacts<br/>token-link portal, no login]
  end

  subgraph Web["nginx (static SPA + /api proxy)"]
  end

  subgraph API["Django 5 + DRF modular monolith"]
    ACC[accounts<br/>roles, RBAC, token auth]
    TK[tickets<br/>status machine, TBOH links,<br/>SLA engine, routing engine]
    CV[conversations<br/>explicit recipients,<br/>approval gate, portal tokens]
    AG[agents<br/>classifier, context, routing,<br/>supplier draft, insights, themes]
    AN[analytics<br/>dashboard + insights metrics]
    OPS[ops<br/>export, change feed, archival,<br/>webhooks, macros, CSAT, portal]
    AU[audit<br/>append-only activity log]
  end

  PG[(PostgreSQL 16)]
  RD[(Redis 7)]
  W[Celery worker]
  B[Celery beat<br/>SLA recalc 5 min,<br/>archival daily]
  LLM[(Optional LLM<br/>OpenAI-compatible)]
  EXT[Webhook receivers<br/>BI, warehouse, chat bridges]
  GW[Mock supplier gateway<br/>simulated delivery]

  A & R --> Web --> API
  S --> Web
  API --> PG
  API --> RD
  W --> PG
  B --> W
  AG -. only if LLM_API_KEY .-> LLM
  AU -- every change --> OPS
  OPS -- signed events --> EXT
  CV --> GW
```

Every state change goes through `audit.services.record`, which is also the single hook for
webhooks. Business rules live in `services.py` modules; views stay thin. All AI steps have a
deterministic fallback, so the app runs fully offline.

## Request path for the demo journeys

| Journey | Path through the system |
|---|---|
| A. Context & linkage | `POST /tickets` → classifier (rules, or LLM if configured) → `sync_auto_links` links same-TBOH tickets → context agent builds the brief from linked history. |
| B. Routing | routing engine scores region, country, availability, expertise, priority fit, shift window (agent's local time), workload → `AssignmentHistory` stores score and reasons → shown on the ticket. Unassign returns it to triage. |
| C. Side conversation | recipients belong to `Conversation`, never to the ticket owner → transfer changes owner only. Suppliers can reply via their portal link. |
| D. SLA & escalation | SLA engine uses priority + check-in + LCD (+ optional regional holiday) → AT_RISK/BREACHED → `Escalation` moves ownership to a manager queue. |
| E. Insights & data | themes mined from tickets, conversations and notes → Insights (this week + samples), CSAT → uncapped export / change feed / webhooks. |

## Cost and complexity: OpsDesk vs "pay per add-on / TPS API"

Indicative, for a team of ~40 agents. Vendor prices change; the point is the shape of the cost,
not the exact figure.

| Capability | Typical SaaS helpdesk route | OpsDesk route |
|---|---|---|
| Ticket linkage by booking (TBOH) | Third-party marketplace app, per-agent fee | Built in (`TicketRelationship`), no extra cost |
| Advanced routing (region, time, availability) | Higher plan tier or routing add-on | Built in, weights editable in Settings |
| Side conversations with free recipients | Add-on, recipients tied to group | Built in, recipients owned by the conversation |
| Travel-aware SLA + direct escalation | Heavy trigger configuration, followers/email workarounds | Built in SLA engine + first-class escalation |
| AI classification / copilot | Per-agent AI add-on | Rules by default; optional small LLM billed per call (cents per thousand tickets at gpt-4o-mini-class prices) |
| Exports beyond ~3K rows, API volume | Higher tier / API step-up charges | Streamed export, change feed and webhooks, no metering |
| Archival / storage | Paid storage or archival add-on | Postgres + object storage (cents per GB-month) |
| Glue between services | Integration platform (TPS) subscriptions | One codebase, one database |

**Run cost for the demo stack**: one small VM (2 vCPU / 4 GB) or a free-tier container host
runs Postgres, Redis, Django, Celery and nginx. LLM spend is zero unless `LLM_API_KEY` is set.

**Complexity**: a single modular monolith with seven Django apps, ~80 REST endpoints, and
45 backend tests + 9 frontend tests + a browser E2E of the demo. No microservices to operate.
