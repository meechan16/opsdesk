from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from config.exceptions import BusinessRuleError
from config.pagination import StandardPagination
from directory.models import Supplier
from tickets.views import get_ticket

from . import services
from .models import Conversation
from .serializers import ConversationSerializer, MessageSerializer, RecipientSerializer


def get_conv(user, pk):
    c = services.visible_conversations(user).filter(pk=pk).first()
    if not c:
        raise BusinessRuleError("Not found.", code="not_found", http_status=404)
    return c


def staff_only(user):
    if user.role == Role.AGENCY:
        raise BusinessRuleError("Not allowed.", code="forbidden", http_status=403)


class ConversationListCreateView(APIView):
    def get(self, request):
        qs = services.visible_conversations(request.user)
        params = request.query_params
        if v := params.get("ticket"):
            qs = qs.filter(ticket_id=v)
        if v := params.get("type"):
            qs = qs.filter(conversation_type=v)
        if v := params.get("status"):
            qs = qs.filter(status=v)
        if v := params.get("search"):
            qs = qs.filter(Q(subject__icontains=v) | Q(ticket__ticket_number__icontains=v) | Q(recipients__email__icontains=v)).distinct()
        p = StandardPagination()
        page = p.paginate_queryset(qs, request)
        return p.get_paginated_response(ConversationSerializer(page, many=True, context={"user": request.user}).data)

    def post(self, request):
        staff_only(request.user)
        d = request.data
        ctype = d.get("conversation_type")
        if ctype not in Conversation.Type.values:
            raise BusinessRuleError("conversation_type must be INTERNAL, SUPPLIER or AGENCY.", code="invalid_type")
        if not (d.get("subject") or "").strip():
            raise BusinessRuleError("Subject is required.", code="subject_required")
        ticket = get_ticket(request.user, d["ticket_id"]) if d.get("ticket_id") else None
        supplier = get_object_or_404(Supplier, pk=d["supplier_id"]) if d.get("supplier_id") else None
        initial = None
        if d.get("message"):
            initial = {"content": d["message"], "visibility": d.get("visibility", "EXTERNAL_MESSAGE"),
                       "approved": bool(d.get("approved")), "ai_drafted": bool(d.get("ai_drafted"))}
        conv = services.create_conversation(actor=request.user, conversation_type=ctype, subject=d["subject"], ticket=ticket,
                                            supplier=supplier, recipients=d.get("recipients") or [], initial_message=initial)
        return Response(ConversationSerializer(conv, context={"user": request.user}).data, status=201)


class ConversationDetailView(APIView):
    def get(self, request, pk):
        c = get_conv(request.user, pk)
        data = ConversationSerializer(c, context={"user": request.user}).data
        data["messages"] = MessageSerializer(services.visible_messages(c, request.user), many=True).data
        if request.user.role != Role.AGENCY:
            from agents.supplier_agent import unanswered_requests

            data["response_tracking"] = unanswered_requests(c)
        return Response(data)


class MessagesView(APIView):
    def get(self, request, pk):
        c = get_conv(request.user, pk)
        return Response(MessageSerializer(services.visible_messages(c, request.user), many=True).data)

    def post(self, request, pk):
        c = get_conv(request.user, pk)
        d = request.data
        msg = services.send_message(c, request.user, content=d.get("content", ""), visibility=d.get("visibility", "EXTERNAL_MESSAGE"),
                                    approved=bool(d.get("approved")), ai_drafted=bool(d.get("ai_drafted")))
        return Response(MessageSerializer(msg).data, status=201)


class InboundView(APIView):
    def post(self, request, pk):
        staff_only(request.user)
        c = get_conv(request.user, pk)
        msg = services.log_inbound(c, request.user, content=request.data.get("content", ""), sender_label=request.data.get("sender_label", ""))
        return Response(MessageSerializer(msg).data, status=201)


class RecipientsView(APIView):
    def post(self, request, pk):
        staff_only(request.user)
        c = get_conv(request.user, pk)
        r = services.add_recipient(c, request.data, request.user)
        return Response(RecipientSerializer(r, context={"user": request.user}).data, status=201)


class RecipientDetailView(APIView):
    def delete(self, request, pk, rid):
        staff_only(request.user)
        c = get_conv(request.user, pk)
        services.remove_recipient(c, rid, request.user)
        return Response(status=204)
