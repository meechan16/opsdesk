from rest_framework import serializers

from accounts.serializers import UserBriefSerializer
from directory.models import Agency, Supplier

from .models import AssignmentHistory, Category, Escalation, Intent, Priority, SLARecord, Ticket, TicketNote
from .services import allowed_transitions


class SLASerializer(serializers.ModelSerializer):
    class Meta:
        model = SLARecord
        fields = ["response_deadline", "resolution_deadline", "sla_status", "travel_urgency", "risk_score", "reasons",
                  "response_met", "resolution_met", "escalation_recommended", "last_calculated_at"]


class TicketListSerializer(serializers.ModelSerializer):
    agency_name = serializers.CharField(source="agency.name", read_only=True)
    agency_region = serializers.CharField(source="agency.region", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", default=None, read_only=True)
    assigned_agent = UserBriefSerializer(read_only=True)
    sla_status = serializers.CharField(source="sla.sla_status", default=None, read_only=True)
    travel_urgency = serializers.CharField(source="sla.travel_urgency", default=None, read_only=True)
    risk_score = serializers.IntegerField(source="sla.risk_score", default=None, read_only=True)
    resolution_deadline = serializers.DateTimeField(source="sla.resolution_deadline", default=None, read_only=True)

    class Meta:
        model = Ticket
        fields = ["id", "ticket_number", "title", "agency", "agency_name", "agency_region", "tboh", "category", "intent",
                  "priority", "status", "classification_status", "assigned_agent", "supplier", "supplier_name",
                  "checkin_date", "lcd", "created_at", "updated_at", "resolved_at", "sla_status", "travel_urgency",
                  "risk_score", "resolution_deadline", "archived_at"]


class AssignmentSerializer(serializers.ModelSerializer):
    previous_agent = UserBriefSerializer(read_only=True)
    new_agent = UserBriefSerializer(read_only=True)
    assigned_by = UserBriefSerializer(read_only=True)

    class Meta:
        model = AssignmentHistory
        fields = ["id", "previous_agent", "new_agent", "assigned_by", "method", "routing_score", "routing_reason", "assigned_at"]


class EscalationSerializer(serializers.ModelSerializer):
    escalated_by = UserBriefSerializer(read_only=True)
    assigned_manager = UserBriefSerializer(read_only=True)
    previous_owner = UserBriefSerializer(read_only=True)
    reason_label = serializers.CharField(source="get_reason_display", read_only=True)
    ticket_number = serializers.CharField(source="ticket.ticket_number", read_only=True)
    ticket_title = serializers.CharField(source="ticket.title", read_only=True)
    ticket_status = serializers.CharField(source="ticket.status", read_only=True)
    ticket_priority = serializers.CharField(source="ticket.priority", read_only=True)
    agency_name = serializers.CharField(source="ticket.agency.name", read_only=True)
    current_owner = UserBriefSerializer(source="ticket.assigned_agent", read_only=True)
    sla_status = serializers.CharField(source="ticket.sla.sla_status", default=None, read_only=True)
    travel_urgency = serializers.CharField(source="ticket.sla.travel_urgency", default=None, read_only=True)
    checkin_date = serializers.DateTimeField(source="ticket.checkin_date", read_only=True)

    class Meta:
        model = Escalation
        fields = ["id", "ticket", "ticket_number", "ticket_title", "ticket_status", "ticket_priority", "agency_name", "reason",
                  "reason_label", "details", "escalated_by", "previous_owner", "assigned_manager", "current_owner", "status",
                  "resolution_notes", "created_at", "resolved_at", "sla_status", "travel_urgency", "checkin_date"]


class TicketDetailSerializer(TicketListSerializer):
    sla = SLASerializer(read_only=True)
    created_by = UserBriefSerializer(read_only=True)
    allowed_transitions = serializers.SerializerMethodField()
    agency_country = serializers.CharField(source="agency.country", read_only=True)
    agency_code = serializers.CharField(source="agency.agency_code", read_only=True)
    open_escalation = serializers.SerializerMethodField()
    csat = serializers.SerializerMethodField()
    themes = serializers.SerializerMethodField()

    class Meta(TicketListSerializer.Meta):
        fields = TicketListSerializer.Meta.fields + [
            "description", "sla", "created_by", "allowed_transitions", "agency_country", "agency_code",
            "classification_confidence", "first_response_at", "ai_summary", "context_summary", "resolution_summary",
            "open_escalation", "product_link", "csat", "themes",
        ]

    def get_allowed_transitions(self, obj):
        return allowed_transitions(obj.status)

    def get_csat(self, obj):
        c = getattr(obj, "csat", None)
        if c is None:
            return None
        return {"rating": c.rating, "comment": c.comment, "created_at": c.created_at}

    def get_themes(self, obj):
        return [{"theme": t.theme, "source": t.source} for t in obj.themes.all()]

    def get_open_escalation(self, obj):
        e = obj.escalations.exclude(status="RESOLVED").select_related("assigned_manager").first()
        return EscalationSerializer(e).data if e else None


class TicketCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    description = serializers.CharField()
    agency = serializers.PrimaryKeyRelatedField(queryset=Agency.objects.all(), required=False)
    tboh = serializers.RegexField(r"^TBOH-\d{4,10}$", error_messages={"invalid": "TBOH must look like TBOH-78291."})
    category = serializers.ChoiceField(choices=Category.choices, required=False, allow_blank=True)
    intent = serializers.ChoiceField(choices=Intent.choices, required=False, allow_blank=True)
    priority = serializers.ChoiceField(choices=Priority.choices, required=False, allow_blank=True)
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False, allow_null=True)
    checkin_date = serializers.DateTimeField(required=False, allow_null=True)
    lcd = serializers.DateTimeField(required=False, allow_null=True)
    auto_classify = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if attrs.get("lcd") and attrs.get("checkin_date") and attrs["lcd"] > attrs["checkin_date"]:
            raise serializers.ValidationError({"lcd": "Last cancellation date cannot be after check-in."})
        return attrs


class TicketUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, required=False)
    description = serializers.CharField(required=False)
    category = serializers.ChoiceField(choices=Category.choices, required=False)
    intent = serializers.ChoiceField(choices=Intent.choices, required=False)
    priority = serializers.ChoiceField(choices=Priority.choices, required=False)
    status = serializers.ChoiceField(choices=["NEW", "OPEN", "PENDING", "RESOLVED", "CLOSED"], required=False)
    tboh = serializers.RegexField(r"^TBOH-\d{4,10}$", required=False)
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False, allow_null=True)
    checkin_date = serializers.DateTimeField(required=False, allow_null=True)
    lcd = serializers.DateTimeField(required=False, allow_null=True)
    product_link = serializers.URLField(max_length=300, required=False, allow_blank=True)


class NoteSerializer(serializers.ModelSerializer):
    author = UserBriefSerializer(read_only=True)

    class Meta:
        model = TicketNote
        fields = ["id", "author", "content", "visibility", "created_at"]
