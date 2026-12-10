from django.db import transaction
from django.utils import timezone

from accounts.models import Role
from audit.services import record
from config.exceptions import BusinessRuleError

from .gateway import get_gateway
from .models import Conversation, ConversationRecipient, Message


def visible_conversations(user):
    qs = Conversation.objects.select_related("ticket", "supplier", "created_by").prefetch_related("recipients")
    if user.role == Role.AGENCY:
        return qs.filter(conversation_type=Conversation.Type.AGENCY, ticket__agency_id=user.agency_id)
    return qs


def visible_messages(conversation, user):
    qs = conversation.messages.select_related("sender", "approved_by")
    if user.role == Role.AGENCY:
        # Internal notes are never exposed to agencies or suppliers.
        qs = qs.filter(visibility=Message.Visibility.EXTERNAL_MESSAGE)
    return qs


def _log(conv, actor, action, summary, metadata=None, internal=True, actor_label=""):
    record(action=action, entity_type="conversation", entity_id=conv.id, ticket=conv.ticket, actor=actor, actor_label=actor_label,
           summary=summary, metadata={"conversation_id": str(conv.id), "subject": conv.subject, **(metadata or {})}, is_internal=internal)


@transaction.atomic
def create_conversation(*, actor, conversation_type, subject, ticket=None, supplier=None, recipients=None, initial_message=None) -> Conversation:
    if conversation_type == Conversation.Type.SUPPLIER and not supplier and ticket and ticket.supplier_id:
        supplier = ticket.supplier
    now = timezone.now()
    conv = Conversation.objects.create(
        ticket=ticket, supplier=supplier, conversation_type=conversation_type, subject=subject,
        created_by=actor, created_at=now,
    )
    for r in recipients or []:
        _add_recipient(conv, r, actor)
    _log(conv, actor, "conversation_created",
         f"{conversation_type.title()} conversation created: {subject} ({conv.recipients.count()} recipient(s))",
         {"recipients": list(conv.recipients.values_list("email", flat=True)), "type": conversation_type})
    if initial_message:
        send_message(conv, actor, **initial_message)
    return conv


def _add_recipient(conv, r: dict, actor) -> ConversationRecipient:
    email = (r.get("email") or "").strip().lower()
    if not email:
        raise BusinessRuleError("Recipient email is required.", code="recipient_required")
    obj, created = ConversationRecipient.objects.get_or_create(
        conversation=conv, email=email,
        defaults={"recipient_type": r.get("recipient_type", "EXTERNAL_EMAIL"), "recipient_reference": r.get("recipient_reference", ""),
                  "name": r.get("name", ""), "added_by": actor},
    )
    if not created:
        raise BusinessRuleError(f"{email} is already a recipient.", code="duplicate_recipient")
    return obj


@transaction.atomic
def add_recipient(conv, r: dict, actor):
    obj = _add_recipient(conv, r, actor)
    _log(conv, actor, "recipient_added", f"Recipient added: {obj.name or obj.email} <{obj.email}>", {"email": obj.email})
    return obj


@transaction.atomic
def remove_recipient(conv, recipient_id, actor):
    obj = conv.recipients.filter(pk=recipient_id).first()
    if not obj:
        raise BusinessRuleError("Recipient not found.", code="not_found", http_status=404)
    email = obj.email
    obj.delete()
    _log(conv, actor, "recipient_removed", f"Recipient removed: {email}", {"email": email})


@transaction.atomic
def send_message(conv, actor, *, content: str, visibility: str, approved: bool = False, ai_drafted: bool = False) -> Message:
    if not content or not content.strip():
        raise BusinessRuleError("Message content is required.", code="content_required")
    if actor.role == Role.AGENCY:
        if conv.conversation_type != Conversation.Type.AGENCY:
            raise BusinessRuleError("Not allowed.", code="forbidden", http_status=403)
        visibility = Message.Visibility.EXTERNAL_MESSAGE
        approved = True
    now = timezone.now()
    recipients = list(conv.recipients.values_list("email", flat=True))
    if visibility == Message.Visibility.INTERNAL_NOTE:
        msg = Message.objects.create(conversation=conv, sender=actor, sender_label=actor.name, content=content,
                                     visibility=visibility, delivery_status=Message.Delivery.INTERNAL, created_at=now, ai_drafted=ai_drafted)
        _log(conv, actor, "conversation_note", f"Internal note on '{conv.subject}'", {"message_id": str(msg.id)})
        return msg
    if not approved:
        raise BusinessRuleError("External messages require explicit human approval before sending.", code="approval_required")
    if conv.conversation_type != Conversation.Type.INTERNAL and not recipients and actor.role != Role.AGENCY:
        raise BusinessRuleError("Add at least one recipient before sending an external message.", code="no_recipients")
    delivery = Message.Delivery.DELIVERED
    if conv.conversation_type == Conversation.Type.SUPPLIER:
        result = get_gateway().send(subject=conv.subject, body=content, recipients=recipients)
        delivery = result["status"]
    elif conv.conversation_type == Conversation.Type.AGENCY:
        delivery = Message.Delivery.DELIVERED if actor.role == Role.AGENCY else Message.Delivery.SIMULATED_DELIVERED
    msg = Message.objects.create(
        conversation=conv, sender=actor, sender_label=actor.name, content=content, visibility=visibility,
        direction=Message.Direction.OUTBOUND if actor.role != Role.AGENCY else Message.Direction.INBOUND,
        delivery_status=delivery, ai_drafted=ai_drafted, approved_by=actor if actor.role != Role.AGENCY else None,
        recipients_snapshot=recipients, created_at=now,
    )
    conv.last_message_at = now
    conv.status = Conversation.State.AWAITING_RESPONSE if actor.role != Role.AGENCY else Conversation.State.RESPONDED
    conv.save(update_fields=["last_message_at", "status"])
    if conv.ticket and actor.role != Role.AGENCY and not conv.ticket.first_response_at and conv.conversation_type == Conversation.Type.AGENCY:
        conv.ticket.first_response_at = now
        conv.ticket.save(update_fields=["first_response_at", "updated_at"])
    if conv.ticket_id:
        from agents.themes import record_themes

        record_themes(conv.ticket, content, "CONVERSATION")
    _log(conv, actor, "message_sent",
         f"Message sent on '{conv.subject}' to {len(recipients)} recipient(s)" + (" [simulated delivery]" if delivery == "SIMULATED_DELIVERED" else ""),
         {"message_id": str(msg.id), "delivery_status": delivery, "ai_drafted": ai_drafted, "recipients": recipients},
         internal=conv.conversation_type != Conversation.Type.AGENCY)
    return msg


@transaction.atomic
def log_inbound(conv, actor, *, content: str, sender_label: str, via: str = "manual") -> Message:
    """Record a reply received from a supplier/agency (logged by staff, or posted via the portal)."""
    if not content or not content.strip():
        raise BusinessRuleError("Message content is required.", code="content_required")
    now = timezone.now()
    msg = Message.objects.create(conversation=conv, sender=None, sender_label=sender_label or "Supplier", content=content,
                                 visibility=Message.Visibility.EXTERNAL_MESSAGE, direction=Message.Direction.INBOUND,
                                 delivery_status=Message.Delivery.RECEIVED, created_at=now)
    conv.status = Conversation.State.RESPONDED
    conv.last_message_at = now
    conv.save(update_fields=["status", "last_message_at"])
    if conv.ticket_id:
        from agents.themes import record_themes

        record_themes(conv.ticket, content, "CONVERSATION")
    _log(conv, actor, "message_received", f"Reply received from {msg.sender_label} on '{conv.subject}'" + (" via portal" if via == "portal" else ""),
         {"message_id": str(msg.id), "via": via}, actor_label="" if actor else f"{msg.sender_label} (portal)")
    return msg
