import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


class Role(models.TextChoices):
    AGENCY = "AGENCY", "Requester / Agency"
    AGENT = "AGENT", "Operations Agent"
    ESCALATION_MANAGER = "ESCALATION_MANAGER", "Escalation Manager"
    LEAD = "LEAD", "Operations Lead"


class Availability(models.TextChoices):
    AVAILABLE = "AVAILABLE", "Available"
    BUSY = "BUSY", "Busy"
    AWAY = "AWAY", "Away"
    OFFLINE = "OFFLINE", "Offline"


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("role", Role.LEAD)
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    email = models.EmailField(unique=True)
    role = models.CharField(max_length=24, choices=Role.choices, default=Role.AGENT, db_index=True)
    agency = models.ForeignKey(
        "directory.Agency", null=True, blank=True, on_delete=models.PROTECT, related_name="users"
    )
    region = models.CharField(max_length=40, blank=True)
    countries = models.JSONField(default=list, blank=True)
    expertise = models.JSONField(default=list, blank=True)
    availability = models.CharField(
        max_length=12, choices=Availability.choices, default=Availability.AVAILABLE
    )
    max_workload = models.PositiveIntegerField(default=12)
    seniority = models.PositiveSmallIntegerField(default=1, help_text="1=junior, 2=mid, 3=senior")
    title = models.CharField(max_length=80, blank=True)
    # Working hours for time-of-day routing. Times are local to `timezone`; an overnight shift
    # has shift_end < shift_start (e.g. 20:00-08:00). No window = always on shift.
    timezone = models.CharField(max_length=40, default="UTC", help_text="IANA time zone, e.g. Asia/Kolkata")
    shift_start = models.TimeField(null=True, blank=True)
    shift_end = models.TimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]
    objects = UserManager()

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.role})"

    @property
    def is_staff_role(self) -> bool:
        return self.role in {Role.AGENT, Role.ESCALATION_MANAGER, Role.LEAD}

    @property
    def is_manager(self) -> bool:
        return self.role in {Role.ESCALATION_MANAGER, Role.LEAD}
