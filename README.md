# OpsDesk

**AI-native B2B travel operations command center.** Built for TBO Hackathon 2026.

OpsDesk gives travel-ops teams a single place for agency tickets, supplier conversations, SLAs and escalations. It knows how close each traveller is to check-in. It remembers every agency's history and links tickets about the same booking (TBOH). It routes work to the best available agent and explains why. AI agents classify, summarise, draft supplier messages and surface insights. A human approves every external message, and when no LLM is configured the app falls back to deterministic rules.

> All data is synthetic. All integrations are mocked. Supplier "delivery" is simulated and clearly labelled. No message ever leaves the app.

---

## Feature checklist (TBO brief, Challenge 1)

Status against every deliverable in the brief. ✅ = built and demoable.

### Problems 1–6 and MVP features

| Brief item | Status | Where to see it |
|---|---|---|
| **P1 · MVP-1 Context-rich tickets**: title, description, agency, TBOH, priority, category/intent, check-in/LCD | ✅ | New ticket dialog; `tickets/models.py` |
| Link by TBOH, agency, intent (no third-party app) | ✅ | Ticket → **Related tickets**; click a TBOH for the **linked-case view** (`/tickets?tboh=…`, includes archived) |
| Intent taxonomy: manual select + auto-suggest (documented) | ✅ | **Suggest with AI**; rules + optional LLM, see [Assumptions](#assumptions) |
| Status flow New → Open → Pending → Escalated → Resolved → Closed | ✅ | `tickets/services.py` transition table |
| Activity timeline (status, assignment, links, escalations) | ✅ | Ticket → Activity timeline |
| **P2 · MVP-2 Routing**: assign / reassign / **unassign** | ✅ | Ticket actions: Assign, Reassign, **Unassign** (back to triage, reason on timeline) |
| Beyond FIFO/LIFO: ≥2 of region, time, priority/ranking, availability | ✅ | Scores region, country, availability, expertise, priority fit, workload (weights in Settings) |
| Views: triage, my queue, by region, by intent, linked-case | ✅ | Tickets tabs: **Triage (unassigned)**, **My queue**, **By region**; intent filter; linked-case view |
| Why a ticket was routed | ✅ | Ticket → Routing card and timeline reasons |
| **P3 · MVP-3 Side conversations** with explicit recipients | ✅ | Contact supplier; recipients owned by the conversation |
| Recipients survive transfer / reassignment | ✅ | Demo step 5; seeded ticket already transferred (shift handover) with a live supplier thread |
| Internal notes vs external replies | ✅ | Timeline composer and conversation composer; agencies/suppliers never see internal notes |
| **P4 · MVP-4 Travel-aware SLA**: priority + check-in/LCD (+ optional region calendar) | ✅ | `tickets/sla.py`; **Regional calendar** in Settings raises urgency when a holiday falls before check-in |
| At-risk / breached on the queue | ✅ | SLA column, **SLA risk** tab, SLA Monitor |
| Escalate to Escalation Manager as a first-class action | ✅ | Escalate → manager queue (Escalations page), ownership changes, on timeline |
| **P5 · MVP-5 Insight loop**: themes (refund delay, inventory sync, special request…) | ✅ | Themes mined from ticket text **and supplier/agency conversations and notes** (`agents/themes.py`) |
| Insights view: top themes this week + sample tickets | ✅ | Insights → **Recurring themes** (This week / Period, expand for sample tickets) |
| Optional: suggested link to product / bug | ✅ | Ticket → **Product / bug** field, suggested on technical and inventory-sync cases |
| Stretch: AI assist over linked history | ✅ | Context brief and AI summary built from linked tickets, no manual stitching |
| **P6 · MVP-6 Data**: persist (refresh never wipes) | ✅ | PostgreSQL: Docker Compose locally, Neon Postgres on the live Vercel deployment |
| Export / API not capped; how to scale | ✅ | **Export CSV** (streamed, no row cap), `GET /tickets/changes` feed, webhooks. See [docs/DATA_AND_SCALE.md](docs/DATA_AND_SCALE.md) |
| Retention / archival stance | ✅ | CLOSED > 90 days archived daily, never deleted; **Archived** tab; Settings → Data retention |
| **MVP-7 Roles & access**: requester, agent, escalation manager, lead; strict agency isolation | ✅ | Demo accounts below; other agencies' records return 404 |

### Nice-to-have (stretch)

| Stretch goal | Status | Where |
|---|---|---|
| Real-time dashboard sync (websocket or polling) | ✅ polling | Dashboard, SLA Monitor, portal auto-refresh |
| Stronger auto-intent from conversation text | ✅ | Multilingual Smart search (EN, Hindi, Hinglish, ES, FR, DE, AR) + themes from conversations |
| Supplier portal thread UX | ✅ | Per-recipient link (copy icon next to each recipient) → `/portal/<token>`: read the thread, reply, no account. Removing the recipient revokes the link |
| Webhooks for ticket create / update | ✅ | Settings → Webhooks: signed `ticket.created` / `ticket.updated`, delivery log, retry, test ping, built-in echo receiver |
| CSAT after resolve | ✅ | Agency sees **How did we do?** on resolved tickets; Insights → CSAT |
| Macros / canned replies with intent-aware suggestions | ✅ | Ticket composer → **Insert macro** (intent matches first, placeholders filled, optional status change); manage in Settings |

### Mentor feedback (post-booking support for TBO's CSX team)

| Mentor ask | Status | Where |
|---|---|---|
| AI can't classify → hand off to a human by **email** | ✅ | Below the confidence threshold the ticket is flagged **and** emailed to the triage address (Settings → AI & automation). Ticket shows an orange **"AI handed this ticket to a human"** banner with the email, a *Send again* button, and an `ai_handoff` timeline/audit event. Real SMTP when `EMAIL_HOST` is set, otherwise clearly labelled **Simulated delivery** |
| Cancellation & refund flow | ✅ | Ticket → **Cancellation & refund** card (cancellation and refund-delay tickets): 1) LCD & policy check (free / penalty / non-refundable, expected refund), 2) supplier cancellation request (AI draft, **human approval required**), 3) record supplier reference, 4) track refund status and amount, 5) notify agency (approval required), then one-click resolve. OpsDesk **never modifies the booking** |
| RAG over past cases | ✅ | Ticket → **Suggested answer**: TF-IDF retrieval (plus the multilingual concept lexicon, so Hinglish finds English precedents) over resolved tickets, then a reply grounded in them with **[OPS-…] citations** linked to the sources. LLM writes it when `LLM_API_KEY` is set (citations validated; ungrounded output falls back), otherwise an extractive composer. **Use as reply** drops it into the composer without citations |

### Submission deliverables

| Deliverable | Status |
|---|---|
| Runnable application | ✅ Docker Compose (below); hosted preview at https://opsdesk-alpha-rosy.vercel.app |
| README: setup, demo accounts, checklist mapped to Problems 1–6 | ✅ this file |
| 3–5 min demo script | ✅ [below](#five-minute-demo-script) |
| Architecture diagram + cost/complexity contrast | ✅ [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| AI tools used | ✅ [below](#ai-tools-used) |

## Quick start (Docker)

```bash
cp .env.example .env        # optional: every value has a demo default
docker compose up --build
```

| Service  | URL                               |
|----------|-----------------------------------|
| Web app  | http://localhost:8080             |
| API      | http://localhost:8080/api/v1/ (also :8000) |
| Health   | http://localhost:8080/api/health  |

The stack runs Postgres 16, Redis 7, Django + Gunicorn, a Celery worker and Celery beat (recalculates SLAs every 5 minutes), plus nginx serving the React build. The backend migrates on start and seeds demo data when the database is empty. Data lives in the `pgdata` volume, so it survives restarts.

Reset the demo data at any time (all timestamps are relative to *now*, so check-in urgency is always live):

```bash
docker compose exec backend python manage.py seed_demo --reset
```

<details><summary>Building behind a TLS-inspecting proxy</summary>

Both Dockerfiles accept an optional build secret `extra_ca`, a PEM CA bundle that pip and npm will trust. Create `compose.ca.yml`:

```yaml
services:
  backend:  { build: { secrets: [extra_ca] } }
  frontend: { build: { secrets: [extra_ca] } }
secrets:
  extra_ca: { file: /path/to/corporate-ca.pem }
```
then run `docker compose -f docker-compose.yml -f compose.ca.yml build`.
</details>

## Local development (without Docker)

Requires Python 3.12+, Node 20+ and PostgreSQL. Redis is optional: without `REDIS_URL`, Celery tasks run inline.

```bash
# backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=postgres://opsdesk:opsdesk@localhost:5432/opsdesk
python manage.py migrate
python manage.py seed_demo --reset
python manage.py runserver 8000

# frontend (second terminal)
cd frontend
npm install
npm run dev                # http://localhost:5173 (proxies /api to :8000)
```

## Demo accounts

All accounts use the password **`demo1234`**. The login page also has one-click demo buttons, which you can switch off with `DEMO_MODE=false`.

| Role               | Email                          | Sees |
|--------------------|--------------------------------|------|
| Operations Agent   | priya.sharma@opsdesk.demo      | Own queue, ticket work, supplier conversations |
| Operations Agent   | arjun.mehta@opsdesk.demo       | (transfer target in the demo) |
| Escalation Manager | vikram.rao@opsdesk.demo        | Escalations, team, full insights |
| Operations Lead    | rahul.kapoor@opsdesk.demo      | Everything, including settings (SLA policy, routing weights, AI threshold) |
| Agency user        | ops@skylinetravels.demo        | Only Skyline's own tickets; never internal notes |
| Agency user        | ops@horizonholidays.demo       | Only Horizon's tickets |

## Five-minute demo script

1. **Log in as Priya** (agent). The dashboard shows queue health, SLA risk and travel-critical tickets.
2. **Scenario A, repeat refund.** Click **New ticket**:
   - Title: "Refund still not received for TBOH-78291 – third follow-up". Description: remaining USD 240 refund, guest checks in tomorrow.
   - Agency: Skyline Travels. TBOH: `TBOH-78291`. Supplier: Hotel Supplier Alpha. Check-in: about 18 h from now.
   - Click **Suggest with AI**. It classifies the ticket as *Refund delay* and shows its confidence and reasoning. Then create the ticket.
3. On the ticket page:
   - **Related tickets** shows the two earlier TBOH-78291 tickets, linked automatically and never merged.
   - **Routing** explains the assignee choice: region, availability, expertise, shift hours, workload.
   - **SLA** shows *At risk* because check-in is under 24 h away.
4. **Scenario C, supplier conversation.** Start a conversation:
   - Pick Alpha contacts as recipients and use the AI draft.
   - The send stays locked until you tick the approval box.
   - Delivery shows as *Simulated*.
5. **Transfer** the ticket to Arjun. The conversation's recipients stay exactly the same, because recipients belong to the conversation, not to the ticket owner.
6. **Scenario D, escalate** with a reason. OpsDesk recommends and assigns Vikram Rao (South Asia manager). The timeline records classification, assignment, conversation, transfer and escalation.
7. **Scenario B, travel-critical.** Open OPS-10106 (Horizon, TBOH-81544, check-in in about 10 h). It sits at the top of the SLA Monitor's critical list.
8. **Log in as Rahul** (lead) and open **Insights**.
   - **Scenario E:** Hotel Supplier Alpha refund delays are concentrated in the last two weeks, plus the agencies with repeat complaints.
   - **Agencies → any agency** shows the memory graph linking tickets, bookings, suppliers and conversations.
   - **Recurring themes**: switch to *This week* and expand *Inventory / availability sync* to see sample tickets mined from supplier replies.
   - Click **Export all (CSV)**: every ticket, archived included, streamed with no row cap (Scenario E, data).
9. *(Optional)* Log in as `ops@skylinetravels.demo`. The agency user sees only Skyline tickets, with internal notes hidden, and can rate resolved tickets (CSAT).

**Extra two minutes, if time allows**

- Tickets → **By region** and **Archived** tabs; open a ticket and click **Unassign** to return it to triage.
- Ticket composer → **Insert macro**: the suggestion matches the ticket's intent and fills in agency, TBOH and supplier.
- Conversations → any supplier thread → the link icon next to a recipient opens their **supplier portal**; reply there and watch it land on the thread.
- Open **TBOH-61877** (click any TBOH, or `/tickets?tboh=TBOH-61877`): the AI was only 35% sure, so it emailed `ops-triage@tbo.demo`. Click **View email**.
- Open **TBOH-61902** (cancel 2 rooms, USD 620): the refund workflow is waiting on the supplier. Record reference `CXL-55120` → **Update refund** → tick approval → **Approve & notify agency** → **Resolve ticket with this summary**.
- On the same ticket click **Find similar cases & draft**: the suggested answer cites past cancellations; **Use as reply** fills the composer.
- Settings (as Rahul) → **Webhooks** → *Use the built-in echo receiver* → Send test, then change a ticket and open **Deliveries**.

The whole flow is automated in `frontend/e2e/demo-flow.mjs`.

## Tests

```bash
cd backend && pytest                    # 64 tests: SLA, routing, RBAC, transitions, linking, conversations, AI fallback, smart search,
                                        # export, change feed, archival, webhooks, macros, CSAT, portal, E2E API workflow,
                                        # AI email handoff, cancellation & refund workflow, RAG retrieval/citations,
                                        # time-of-day (shift-window) routing
cd frontend && npm test                 # 9 vitest/RTL tests
cd frontend && npm run typecheck
# browser E2E of the demo (needs seeded backend + running frontend, and a Chrome/Chromium)
cd frontend && BASE_URL=http://localhost:8080 CHROME_PATH=/usr/bin/google-chrome npm run e2e
```

Run `seed_demo --reset` before each E2E run, because the test creates tickets. The E2E expects Priya to win routing, so run the backend with `ROUTING_NOW=2026-12-14T06:30:00Z` (or during her 08:00–20:00 IST shift).

## Configuration

Set these in `.env`. Every value is optional.

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | dev key | **Set in production** |
| `DJANGO_DEBUG` | `false` | |
| `DJANGO_ALLOWED_HOSTS` / `CORS_ALLOWED_ORIGINS` | `*` / localhost | |
| `DATABASE_URL` | local Postgres | Compose sets this |
| `REDIS_URL` | unset → Celery runs inline | Compose sets this |
| `LLM_API_KEY` | empty → rule-based agents | Any OpenAI-compatible provider |
| `LLM_BASE_URL`, `LLM_MODEL` | OpenAI, `gpt-4o-mini` | |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES` | 20, 2 | |
| `AI_CONFIDENCE_THRESHOLD` | 0.6 | Below this, AI suggestions are flagged for review |
| `DEMO_MODE` | `true` | Enables demo-login buttons |
| `ARCHIVE_AFTER_DAYS` | 90 | Default retention window (the Lead can change it in Settings) |
| `WEBHOOKS_ALLOW_PRIVATE` | `false` | Allow webhook targets on private/loopback addresses (local testing only) |
| `WEBHOOK_TIMEOUT_SECONDS` | 4 | Per-delivery timeout |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | unset → simulated | SMTP for AI handoff emails. Without `EMAIL_HOST` emails are stored and logged as *Simulated delivery* |
| `DEFAULT_FROM_EMAIL` | `OpsDesk <opsdesk-noreply@tbo.demo>` | Sender for handoff emails |
| `HANDOFF_EMAIL` | `ops-triage@tbo.demo` | Default human triage address (the Lead can override it in Settings) |
| `FRONTEND_URL` | Vercel preview URL | Used for ticket links inside emails |
| `THROTTLE_PORTAL` | `30/min` | Rate limit for the token-link portal and echo receiver |

The LLM key is read only on the server. The frontend never sees it.

## Architecture

```
frontend/  React 19 + TypeScript + Vite + Tailwind v4, shadcn-style components (Radix),
           TanStack Query, React Hook Form + Zod, Recharts
backend/   Django 5 + DRF modular monolith (business logic in services.py, thin views)
  accounts/       custom User (role, region, expertise, availability, workload), token auth, RBAC
  directory/      agencies, suppliers + contacts, system settings, agency intelligence, seed_demo
  tickets/        tickets, status machine, TBOH linking, notes, assignments, escalations
                  sla.py (travel-aware SLA engine)  routing.py (explainable scoring)
  conversations/  supplier/agency conversations, recipients, approval gate, MockSupplierGateway
  agents/         classifier, context, routing, supplier-draft, insights agents + orchestrator,
                  LLM client with JSON mode, retries and rule fallback; AIExecution log
                  handoff.py (low confidence → email a human)  rag.py (retrieve resolved cases → cited answer)
  analytics/      dashboard + insights metrics (cached, invalidated on activity)
  ops/            uncapped export + change feed, archival job, webhooks, macros, CSAT, supplier portal,
                  refunds.py (cancellation & refund workflow), email.py (SMTP or labelled simulated delivery)
  audit/          append-only ActivityLog for every state change (also the webhook hook point)
```

Key rules the code enforces:

- Tickets with the same TBOH are **linked, never merged**. Similar-intent and same-supplier tickets are suggested.
- **Travel-aware SLA.** Urgency (NORMAL → CRITICAL) comes from check-in and last-cancellation-date proximity, combined with elapsed SLA. SLAs pause while a ticket is PENDING.
- **Routing** never assigns to AWAY or OFFLINE agents, or to anyone at full workload. If no one qualifies, the ticket stays unassigned and the event is audited.
- **Time-of-day routing.** Each agent has a shift window in their own time zone (Team page; overnight shifts supported). Off-shift agents are not auto-assigned, the last hour of a shift scores lower, and if nobody is on shift an after-hours fallback picks from off-shift agents and says so in the reasons. Toggle and tune it in Settings → Time-of-day routing. The seed runs a follow-the-sun South Asia desk (Priya 08–20, Arjun 12–24, Kavya 20–08 IST). For a scripted demo at any hour, pin the routing clock with `ROUTING_NOW=2026-12-14T06:30:00Z` (12:00 IST).
- **External messages need an explicit human approval flag**, enforced server-side. Internal notes are never visible to agency users.
- **AI suggestions never overwrite fields a human set.** Every AI run is recorded with its inputs, outputs, confidence and whether it used the fallback.
- Agency users are scoped to their own agency. Records from other agencies return 404.

API conventions: everything is under `/api/v1/` with token auth. Errors use the envelope `{"error": {"code", "message", "fields"}}`. Lists are paginated, and login and AI endpoints are rate-limited.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the system diagram and the cost/complexity
contrast, and [docs/DATA_AND_SCALE.md](docs/DATA_AND_SCALE.md) for export, sync, retention and scaling.

## Assumptions

Stated as the brief asks:

- **Demo login, not a real IdP.** Token auth with seeded demo users (password `demo1234`). Production would use TBO's SSO (OIDC/SAML); roles map 1:1.
- **Single-tenant TBO organization.** Agencies are isolated by `agency_id` on every query; multi-tenant is out of scope.
- **Simulated agent availability and regional calendars.** Availability is a field on each user (Available / Busy / Away / Offline) that the Team page edits; holidays are configured per region in Settings.
- **Intent model = rules first, optional lightweight LLM.** A keyword/phrase rule classifier with confidence scores runs by default; set `LLM_API_KEY` for an OpenAI-compatible model with JSON output. Low-confidence results are flagged for human review and AI never overwrites a field a human set. Smart search uses a local multilingual concept lexicon + BM25.
- **Handoff email is simulated unless SMTP is configured.** It is sent once per ticket automatically (staff can resend), and the UI always shows whether delivery was simulated, sent or failed.
- **Refund amounts are entered by the agent.** There is no booking-system integration, so booking amount, penalty and refund come from the agent and the supplier's reply; the LCD-based policy check is a suggestion the agent confirms.
- **RAG corpus = resolved tickets with a resolution summary.** Retrieval is local TF-IDF (no paid key, fits Vercel limits); it improves as more tickets are resolved with good summaries.
- **Supplier email is simulated.** `MockSupplierGateway` records "delivered (simulated)"; suppliers reply through their portal link or staff log replies manually.
- **SLA targets and thresholds are proposed demo defaults**, not TBO commitments; they are editable data.

## AI tools used

- **Claude (Anthropic), via Claude Code and claude.ai projects**: architecture, backend and frontend code, tests, seed data, documentation, the brief audit, the pitch deck, and the demo-video scripts (recorded with Playwright, captions generated from the script).
- **Kokoro TTS (open-weight, Apache-2.0)**: English and Hindi voice-over for the demo video.
- **In the product**: rule-based agents by default; any OpenAI-compatible model (default `gpt-4o-mini`) when `LLM_API_KEY` is set. Smart search, RAG retrieval and routing need no model at all.

How we used them: Claude wrote code against the brief and our PRD; every change was run through the backend tests, the frontend tests and the scripted browser E2E before merging, and the team reviewed and merged each pull request.

## Known limitations

- Supplier and agency email is simulated (`MockSupplierGateway`). Nothing is sent. AI handoff emails are simulated too unless `EMAIL_HOST` is set. Inbound replies can be logged manually.
- There is no real TBO system integration. Booking data comes from ticket fields only.
- Rule-based fallback agents cover the seeded intents well. Free-form edge cases are better with an LLM key.
- Realtime is polling, not websockets. The change feed and webhooks are the integration path.
- The live Vercel deployment uses Neon Postgres (free tier, connected through the Vercel Marketplace), so edits persist. The first request after a deploy migrates and, if the database is empty, seeds the demo data. Without `DATABASE_URL` the function falls back to a pre-seeded SQLite file per instance, where edits do not persist.
