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
    resolved_7d = serializers.IntegerField(read_only=True, default=0)
    breached_open = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = User
        fields = ["id", "name", "email", "role", "region", "countries", "expertise", "availability", "max_workload",
                  "seniority", "title", "is_active", "active_tickets", "resolved_7d", "breached_open"]
        read_only_fields = ["id", "email", "role"]
