from rest_framework import serializers

from .models import Conversation, ConversationRecipient, Message


class RecipientSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConversationRecipient
        fields = ["id", "recipient_type", "recipient_reference", "name", "email", "created_at", "portal_token"]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        user = self.context.get("user")
        # The portal link is a bearer secret for that recipient: only operations staff may see it.
        if user is None or getattr(user, "role", None) == "AGENCY":
            data.pop("portal_token", None)
        return data


class MessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.SerializerMethodField()
    approved_by_name = serializers.CharField(source="approved_by.name", default=None, read_only=True)

    class Meta:
        model = Message
        fields = ["id", "sender", "sender_name", "content", "visibility", "direction", "delivery_status", "ai_drafted",
                  "approved_by_name", "recipients_snapshot", "created_at"]

    def get_sender_name(self, obj):
        return obj.sender.name if obj.sender else obj.sender_label


class ConversationSerializer(serializers.ModelSerializer):
    recipients = RecipientSerializer(many=True, read_only=True)
    ticket_number = serializers.CharField(source="ticket.ticket_number", default=None, read_only=True)
    ticket_owner = serializers.CharField(source="ticket.assigned_agent.name", default=None, read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", default=None, read_only=True)
    created_by_name = serializers.CharField(source="created_by.name", default=None, read_only=True)
    message_count = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = ["id", "ticket", "ticket_number", "ticket_owner", "supplier", "supplier_name", "conversation_type", "subject",
                  "status", "created_by", "created_by_name", "created_at", "last_message_at", "recipients", "message_count"]

    def get_message_count(self, obj):
        user = self.context.get("user")
        qs = obj.messages.all()
        if user is not None and user.role == "AGENCY":
            qs = qs.filter(visibility="EXTERNAL_MESSAGE")
        return qs.count()
