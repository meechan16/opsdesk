from rest_framework import serializers

from .models import User
from .permissions import capabilities_for


class UserBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "name", "email", "role", "region", "availability", "title"]


class UserSerializer(serializers.ModelSerializer):
    agency_name = serializers.CharField(source="agency.name", default=None, read_only=True)
    capabilities = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "name", "email", "role", "agency", "agency_name", "region", "countries", "expertise",
                  "availability", "max_workload", "seniority", "title", "is_active", "capabilities"]

    def get_capabilities(self, obj):
        return capabilities_for(obj)


class TeamMemberSerializer(serializers.ModelSerializer):
    active_tickets = serializers.IntegerField(read_only=True, default=0)
    shift_now = serializers.SerializerMethodField()
    resolved_7d = serializers.IntegerField(read_only=True, default=0)
    breached_open = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = User
        fields = ["id", "name", "email", "role", "region", "countries", "expertise", "availability", "max_workload",
                  "seniority", "title", "is_active", "active_tickets", "resolved_7d", "breached_open",
                  "timezone", "shift_start", "shift_end", "shift_now"]
        read_only_fields = ["id", "email", "role"]

    def validate_timezone(self, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise serializers.ValidationError("Unknown time zone (use an IANA name such as Asia/Kolkata).")
        return value

    def get_shift_now(self, obj):
        """Live shift state for the Team page: on shift / ending soon / off shift."""
        from directory.config_service import get_setting
        from tickets import routing

        cfg = get_setting("routing_shifts")
        c = routing.Candidate(str(obj.id), obj.name, obj.region, obj.countries, obj.expertise, obj.availability,
                              obj.max_workload, 0, obj.seniority, obj.timezone, obj.shift_start, obj.shift_end)
        return routing.shift_status(c, routing.routing_now(), int(cfg.get("ending_soon_minutes", 60)))
