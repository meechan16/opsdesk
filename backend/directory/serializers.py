from rest_framework import serializers

from .models import Agency, Supplier, SupplierContact


class AgencySerializer(serializers.ModelSerializer):
    total_tickets = serializers.IntegerField(read_only=True, default=0)
    open_tickets = serializers.IntegerField(read_only=True, default=0)
    avg_resolution_hours = serializers.FloatField(read_only=True, default=None)
    last_activity = serializers.DateTimeField(read_only=True, default=None)

    class Meta:
        model = Agency
        fields = ["id", "name", "agency_code", "country", "region", "email", "phone", "tier", "created_at",
                  "total_tickets", "open_tickets", "avg_resolution_hours", "last_activity"]
        read_only_fields = ["id", "created_at"]


class SupplierContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierContact
        fields = ["id", "name", "email", "role"]


class SupplierSerializer(serializers.ModelSerializer):
    contacts = SupplierContactSerializer(many=True, read_only=True)

    class Meta:
        model = Supplier
        fields = ["id", "name", "supplier_code", "supplier_type", "region", "contact_email", "status", "contacts"]
