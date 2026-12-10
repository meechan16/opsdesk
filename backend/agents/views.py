from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsManagerRole, IsStaffRole
from analytics import metrics
from config.exceptions import BusinessRuleError
from tickets.views import get_ticket

from . import classifier, context_agent, orchestrator, supplier_agent
from .insights_agent import generate_findings
from .models import AIExecution


class AIBase(APIView):
    throttle_scope = "ai"


class ClassifyView(AIBase):
    def post(self, request):
        title = request.data.get("title", "")
        desc = request.data.get("description", "")
        if not title.strip() and not desc.strip():
            raise BusinessRuleError("Title or description is required.", code="content_required")
        res = classifier.classify(title, desc)
        from directory.config_service import get_setting

        res["threshold"] = get_setting("automation")["ai_confidence_threshold"]
        res["needs_review"] = res["confidence"] < res["threshold"]
        return Response(res)


class ContextView(AIBase):
    permission_classes = [IsStaffRole]

    def post(self, request):
        return Response(context_agent.build_context(get_ticket(request.user, request.data.get("ticket_id", ""))))


class DraftSupplierMessageView(AIBase):
    permission_classes = [IsStaffRole]

    def post(self, request):
        t = get_ticket(request.user, request.data.get("ticket_id", ""))
        conv = None
        if cid := request.data.get("conversation_id"):
            from conversations.models import Conversation

            conv = Conversation.objects.filter(pk=cid).first()
        return Response(supplier_agent.draft_message(t, conv))


class AnalyzeTicketView(AIBase):
    permission_classes = [IsStaffRole]

    def post(self, request):
        return Response(orchestrator.analyze_ticket(get_ticket(request.user, request.data.get("ticket_id", ""))))


class GenerateInsightsView(AIBase):
    permission_classes = [IsManagerRole]

    def post(self, request):
        return Response(generate_findings(metrics.parse_filters(request.data)))


class ExecutionsView(APIView):
    permission_classes = [IsManagerRole]

    def get(self, request):
        qs = AIExecution.objects.all()
        if v := request.query_params.get("agent"):
            qs = qs.filter(agent_name=v)
        return Response([
            {"id": str(e.id), "agent_name": e.agent_name, "provider": e.provider, "model_name": e.model_name, "status": e.status,
             "confidence": e.confidence, "execution_time_ms": e.execution_time_ms, "created_at": e.created_at,
             "input_reference": e.input_reference, "output": e.output, "error": e.error}
            for e in qs[:100]
        ])
