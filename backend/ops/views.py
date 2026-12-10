from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import IsLead, IsManagerRole, IsStaffRole
from audit.services import record
from config.exceptions import BusinessRuleError
from conversations.models import ConversationRecipient
from tickets import services as ticket_services
from tickets.serializers import TicketDetailSerializer, TicketListSerializer
from tickets.views import filter_tickets, get_ticket

from . import archival, export, services, webhooks
from .models import Macro, WebhookDelivery, WebhookEndpoint


def _truthy(v) -> bool:
    return str(v).lower() in ("1", "true", "yes")


# ---------------------------------------------------------------- export / sync
class TicketExportView(APIView):
    """Streams every matching ticket. No row cap; scoped to what the caller may see."""

    def get(self, request):
        params = request.query_params.copy()
        if _truthy(params.get("include_archived")) and not params.get("archived"):
            params["archived"] = "all"
        qs = filter_tickets(ticket_services.visible_tickets(request.user), params, request.user)
        fmt = params.get("as", "csv")
        if fmt not in ("csv", "jsonl"):
            raise BusinessRuleError("as must be csv or jsonl.", code="invalid_format")
        n = qs.count()
        record(action="export_generated", entity_type="system", entity_id=request.user.id, actor=request.user,
               summary=f"Exported {n} ticket(s) as {fmt.upper()}", metadata={"rows": n, "format": fmt,
                                                                             "filters": {k: v for k, v in params.items() if k != "page"}})
        stamp = timezone.now().strftime("%Y%m%d-%H%M")
        if fmt == "csv":
            resp = StreamingHttpResponse(export.stream_csv(qs), content_type="text/csv; charset=utf-8")
        else:
            resp = StreamingHttpResponse(export.stream_jsonl(qs), content_type="application/x-ndjson")
        resp["Content-Disposition"] = f'attachment; filename="opsdesk-tickets-{stamp}.{fmt}"'
        resp["X-Total-Rows"] = str(n)
        resp["Access-Control-Expose-Headers"] = "X-Total-Rows, Content-Disposition"
        return resp


class TicketChangesView(APIView):
    """Incremental, resumable change feed for near-realtime sync (poll with next_cursor)."""

    permission_classes = [IsStaffRole]

    def get(self, request):
        try:
            limit = max(1, min(1000, int(request.query_params.get("limit", 500))))
        except ValueError:
            limit = 500
        qs = ticket_services.visible_tickets(request.user)
        batch, nxt, more = export.changes(qs, request.query_params.get("cursor"), request.query_params.get("since"), limit)
        return Response({"results": TicketListSerializer(batch, many=True).data, "next_cursor": nxt, "has_more": more,
                         "server_time": timezone.now().isoformat()})


# ---------------------------------------------------------------- archival
class ArchivalView(APIView):
    permission_classes = [IsManagerRole]

    def get(self, request):
        return Response(archival.stats())

    def post(self, request):
        if request.user.role != Role.LEAD:
            raise BusinessRuleError("Only the Operations Lead can run archival.", code="forbidden", http_status=403)
        res = archival.archive_closed(actor=request.user)
        return Response({**res, **archival.stats()})


# ---------------------------------------------------------------- unassign / CSAT / product link
class UnassignView(APIView):
    permission_classes = [IsStaffRole]

    def post(self, request, pk):
        t = get_ticket(request.user, pk)
        ticket_services.unassign(t, request.user, reason=(request.data.get("reason") or "")[:200])
        return Response(TicketDetailSerializer(get_ticket(request.user, pk)).data)


class CSATView(APIView):
    def post(self, request, pk):
        t = get_ticket(request.user, pk)
        services.submit_csat(t, request.user, request.data.get("rating"), request.data.get("comment", ""))
        return Response(TicketDetailSerializer(get_ticket(request.user, pk)).data, status=201)


class CSATInsightsView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        from analytics import metrics

        qs = metrics.base_qs(metrics.parse_filters(request.query_params))
        if request.user.role == Role.AGENT:
            qs = qs.filter(assigned_agent=request.user)
        return Response(services.csat_summary(qs))


# ---------------------------------------------------------------- macros
def _macro_out(m: Macro) -> dict:
    return {"id": str(m.id), "title": m.title, "body": m.body, "intents": m.intents, "visibility": m.visibility,
            "set_status": m.set_status, "usage_count": m.usage_count, "is_active": m.is_active, "created_at": m.created_at}


def _macro_in(data, m: Macro | None = None) -> Macro:
    from tickets.models import Intent

    m = m or Macro()
    if "title" in data or m.pk is None:
        m.title = (data.get("title") or "").strip()[:120]
        if not m.title:
            raise BusinessRuleError("Title is required.", code="title_required")
    if "body" in data or m.pk is None:
        m.body = (data.get("body") or "").strip()
        if not m.body:
            raise BusinessRuleError("Body is required.", code="body_required")
    if "intents" in data:
        intents = data.get("intents") or []
        if not isinstance(intents, list) or any(i not in Intent.values for i in intents):
            raise BusinessRuleError("Unknown intent in intents.", code="invalid_intent")
        m.intents = intents
    if "visibility" in data:
        if data["visibility"] not in Macro.Visibility.values:
            raise BusinessRuleError("Invalid visibility.", code="invalid_visibility")
        m.visibility = data["visibility"]
    if "set_status" in data:
        if data["set_status"] not in ("", "OPEN", "PENDING", "RESOLVED"):
            raise BusinessRuleError("set_status must be blank, OPEN, PENDING or RESOLVED.", code="invalid_status")
        m.set_status = data["set_status"]
    if "is_active" in data:
        m.is_active = bool(data["is_active"])
    return m


class MacroListView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request):
        if tid := request.query_params.get("ticket"):
            return Response(services.suggest_macros(get_ticket(request.user, tid), request.user))
        return Response([_macro_out(m) for m in Macro.objects.all()])

    def post(self, request):
        if request.user.role not in (Role.LEAD, Role.ESCALATION_MANAGER):
            raise BusinessRuleError("Only managers and leads can create macros.", code="forbidden", http_status=403)
        m = _macro_in(request.data)
        m.created_by = request.user
        m.save()
        return Response(_macro_out(m), status=201)


class MacroDetailView(APIView):
    permission_classes = [IsManagerRole]

    def patch(self, request, pk):
        m = _macro_in(request.data, get_object_or_404(Macro, pk=pk))
        m.save()
        return Response(_macro_out(m))

    def delete(self, request, pk):
        get_object_or_404(Macro, pk=pk).delete()
        return Response(status=204)


class MacroUseView(APIView):
    permission_classes = [IsStaffRole]

    def post(self, request, pk):
        m = get_object_or_404(Macro, pk=pk, is_active=True)
        t = get_ticket(request.user, request.data.get("ticket") or "")
        return Response(services.use_macro(m, t, request.user))


# ---------------------------------------------------------------- webhooks
def _ep_out(ep: WebhookEndpoint, reveal=False) -> dict:
    last = ep.deliveries.first()
    return {"id": str(ep.id), "name": ep.name, "url": ep.url, "events": ep.events or WebhookEndpoint.EVENTS, "is_active": ep.is_active,
            "secret": ep.secret if reveal else ep.secret[:6] + "…", "created_at": ep.created_at,
            "deliveries": ep.deliveries.count(), "failures": ep.deliveries.filter(success=False).count(),
            "last_delivery": {"success": last.success, "status_code": last.status_code, "created_at": last.created_at} if last else None}


def _d_out(d: WebhookDelivery) -> dict:
    return {"id": str(d.id), "event": d.event, "event_id": str(d.event_id), "success": d.success, "status_code": d.status_code,
            "error": d.error, "attempts": d.attempts, "duration_ms": d.duration_ms, "created_at": d.created_at,
            "delivered_at": d.delivered_at, "ticket_number": (d.payload.get("ticket") or {}).get("ticket_number"),
            "action": d.payload.get("action")}


def _events(v):
    v = v if isinstance(v, list) else []
    bad = [e for e in v if e not in WebhookEndpoint.EVENTS]
    if bad:
        raise BusinessRuleError(f"Unknown event(s): {', '.join(bad)}", code="invalid_event")
    return v


class WebhookListView(APIView):
    permission_classes = [IsLead]

    def get(self, request):
        return Response({"events": WebhookEndpoint.EVENTS, "results": [_ep_out(e) for e in WebhookEndpoint.objects.all()]})

    def post(self, request):
        d = request.data
        name = (d.get("name") or "").strip()[:80]
        if not name:
            raise BusinessRuleError("Name is required.", code="name_required")
        ep = WebhookEndpoint.objects.create(name=name, url=webhooks.validate_url(d.get("url")), events=_events(d.get("events")),
                                            created_by=request.user)
        webhooks.invalidate()
        record(action="webhook_created", entity_type="webhook", entity_id=ep.id, actor=request.user, summary=f"Webhook '{name}' added → {ep.url}")
        return Response(_ep_out(ep, reveal=True), status=201)


class WebhookDetailView(APIView):
    permission_classes = [IsLead]

    def get(self, request, pk):
        ep = get_object_or_404(WebhookEndpoint, pk=pk)
        return Response({**_ep_out(ep, reveal=True), "recent": [_d_out(x) for x in ep.deliveries.all()[:25]]})

    def patch(self, request, pk):
        ep = get_object_or_404(WebhookEndpoint, pk=pk)
        d = request.data
        if "url" in d:
            ep.url = webhooks.validate_url(d["url"])
        if "name" in d:
            ep.name = (d["name"] or ep.name)[:80]
        if "events" in d:
            ep.events = _events(d["events"])
        if "is_active" in d:
            ep.is_active = bool(d["is_active"])
        ep.save()
        webhooks.invalidate()
        return Response(_ep_out(ep))

    def delete(self, request, pk):
        get_object_or_404(WebhookEndpoint, pk=pk).delete()
        webhooks.invalidate()
        return Response(status=204)


class WebhookTestView(APIView):
    permission_classes = [IsLead]

    def post(self, request, pk):
        ep = get_object_or_404(WebhookEndpoint, pk=pk)
        d = WebhookDelivery.objects.create(endpoint=ep, event="ping", payload={"event": "ping", "occurred_at": timezone.now().isoformat(),
                                                                               "message": "OpsDesk webhook test"})
        d.payload["id"] = str(d.event_id)
        d.save(update_fields=["payload"])
        webhooks.deliver(d)
        return Response(_d_out(d))


class WebhookRetryView(APIView):
    permission_classes = [IsLead]

    def post(self, request, pk):
        d = get_object_or_404(WebhookDelivery.objects.select_related("endpoint"), pk=pk)
        if not d.success:
            webhooks.deliver(d)
        return Response(_d_out(d))


class WebhookEchoView(APIView):
    """Demo receiver: accepts any webhook POST and returns 204, so deliveries can be shown
    end to end without an external service (point an endpoint at /api/v1/webhooks/echo)."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "portal"

    def post(self, request):
        return Response(status=204)


# ---------------------------------------------------------------- supplier / agency portal (no login)
class PortalView(APIView):
    """Recipient-scoped thread view. The URL token is the credential; only external messages are shown."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "portal"

    def _recipient(self, token):
        r = ConversationRecipient.objects.select_related("conversation__ticket__agency", "conversation__supplier").filter(portal_token=token).first()
        if not r or not token:
            raise BusinessRuleError("This link is invalid or has been revoked.", code="not_found", http_status=404)
        return r

    def get(self, request, token):
        return Response(services.portal_view(self._recipient(token)))

    def post(self, request, token):
        r = self._recipient(token)
        services.portal_reply(r, request.data.get("content", ""))
        return Response(services.portal_view(r), status=201)


# ---------------------------------------------------------------- AI handoff (email to a human)
class TicketHandoffView(APIView):
    """GET: handoff emails for a ticket. POST: manually hand the ticket to the human triage address."""

    permission_classes = [IsStaffRole]

    def get(self, request, pk):
        from agents.handoff import handoff_address

        from . import email as mailer

        t = get_ticket(request.user, pk)
        return Response({"to": handoff_address(), "backend": mailer.backend_label(), "smtp_configured": mailer.smtp_configured(),
                         "emails": [mailer.as_dict(e) for e in t.emails.all()]})

    def post(self, request, pk):
        from agents import handoff
        from directory.config_service import get_setting

        from . import email as mailer

        t = get_ticket(request.user, pk)
        threshold = get_setting("automation")["ai_confidence_threshold"]
        result = {"intent": t.intent, "confidence": t.classification_confidence or 0, "alternatives": [],
                  "reasoning": "Manual handoff requested by staff."}
        from agents.models import AIExecution

        last = AIExecution.objects.filter(agent_name="classifier", input_reference__ticket_id=str(t.id)).first()
        if last:
            result.update({k: v for k, v in last.output.items() if k in ("intent", "confidence", "alternatives", "reasoning")})
        reason = (request.data.get("reason") or "").strip()[:300] or f"{request.user.name} asked for a human review."
        sent = handoff.hand_off(t, result, threshold, actor=request.user, reason=reason, force=True)
        if not sent:
            raise BusinessRuleError("No handoff email address is configured.", code="no_handoff_address")
        return Response(mailer.as_dict(sent), status=201)


# ---------------------------------------------------------------- cancellation & refund workflow
class RefundCaseView(APIView):
    permission_classes = [IsStaffRole]

    def get(self, request, pk):
        from . import refunds

        t = get_ticket(request.user, pk)
        return Response(refunds.serialize(getattr(t, "refund_case", None), t))

    def post(self, request, pk):
        from . import refunds

        t = get_ticket(request.user, pk)
        action = request.data.get("action") or "start"
        if action == "start":
            case = refunds.start(t, request.user, request.data)
        else:
            case = getattr(t, "refund_case", None)
            if case is None:
                raise BusinessRuleError("Start the cancellation & refund workflow first.", code="no_case")
            case = refunds.act(case, request.user, action, request.data)
        t = get_ticket(request.user, pk)
        return Response(refunds.serialize(case, t), status=201 if action == "start" else 200)


# ---------------------------------------------------------------- RAG suggested answer
class SuggestedAnswerView(APIView):
    permission_classes = [IsStaffRole]

    def post(self, request, pk):
        from agents import rag

        t = get_ticket(request.user, pk)
        out = rag.suggest_answer(t)
        record(action="ai_rag_answer", entity_type="ticket", entity_id=t.id, ticket=t, actor_label="ai:rag",
               summary=(f"Suggested answer grounded in {len(out['sources'])} past case(s): " + ", ".join(s["ticket_number"] for s in out["sources"]))
               if out["sources"] else "No similar resolved cases found for a suggested answer",
               metadata={"sources": [s["ticket_number"] for s in out["sources"]], "provider": out["provider"],
                         "requested_by": request.user.name}, is_internal=True)
        return Response(out)
