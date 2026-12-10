import uuid

from django.db import models


class Agency(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    agency_code = models.CharField(max_length=24, unique=True)
    country = models.CharField(max_length=60)
    region = models.CharField(max_length=40, db_index=True)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True)
    tier = models.CharField(max_length=20, default="STANDARD")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "agencies"

    def __str__(self):
        return self.name


class Supplier(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE"
        DEGRADED = "DEGRADED"
        INACTIVE = "INACTIVE"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    supplier_code = models.CharField(max_length=24, unique=True)
    supplier_type = models.CharField(max_length=30, default="HOTEL")
    region = models.CharField(max_length=40)
    contact_email = models.EmailField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SupplierContact(models.Model):
    """Named contacts at a supplier that can be added as conversation recipients."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=120)
    email = models.EmailField()
    role = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["name"]


class SystemSetting(models.Model):
    """Key/value JSON configuration (SLA policy, urgency thresholds, routing weights)."""

    key = models.CharField(max_length=60, primary_key=True)
    value = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)
