from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrator"
        ENGINEER = "engineer", "Engineer"
        SUPERVISOR = "supervisor", "Supervisor"

    role = models.CharField(max_length=12, choices=Role.choices, default=Role.ENGINEER)

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)


class Machine(models.Model):
    machine_id = models.CharField(max_length=40, unique=True)   # e.g. M-HP200
    model = models.CharField(max_length=80)                      # e.g. HP-200
    name = models.CharField(max_length=160)                      # e.g. Hydraulic forming press

    class Meta:
        ordering = ["machine_id"]

    def __str__(self):
        return f"{self.model} ({self.machine_id})"


class Manual(models.Model):
    machine = models.ForeignKey(Machine, on_delete=models.CASCADE, related_name="manuals")
    document_id = models.CharField(max_length=60)               # e.g. HP-OPS-01
    revision = models.CharField(max_length=20)                  # e.g. 1.0
    title = models.CharField(max_length=200, blank=True)
    file = models.FileField(upload_to="manuals/")
    page_count = models.PositiveIntegerField(default=0)
    is_current = models.BooleanField(default=True)              # older revisions are superseded
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("document_id", "revision")]
        ordering = ["machine__machine_id", "document_id"]

    def __str__(self):
        return f"{self.document_id} rev {self.revision}"


class Passage(models.Model):
    manual = models.ForeignKey(Manual, on_delete=models.CASCADE, related_name="passages")
    machine_id = models.CharField(max_length=40, db_index=True)  # denormalised for filtering
    page_number = models.PositiveIntegerField()                  # one-based PDF page
    chunk_index = models.PositiveIntegerField(default=0)
    heading = models.CharField(max_length=200, blank=True)
    text = models.TextField()

    class Meta:
        ordering = ["manual_id", "page_number", "chunk_index"]


class Query(models.Model):
    ANSWERED, INSUFFICIENT = "answered", "insufficient_evidence"
    STATUS = [(ANSWERED, "Answered"), (INSUFFICIENT, "Insufficient evidence")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="queries")
    machine = models.ForeignKey(Machine, on_delete=models.CASCADE, related_name="queries")
    question = models.TextField()
    answer = models.TextField()
    status = models.CharField(max_length=24, choices=STATUS)
    sources = models.JSONField(default=list)       # cited passages (doc id, revision, page, text, url)
    considered = models.JSONField(default=list)    # pages retrieved but not cited (for supervisors)
    engine = models.CharField(max_length=120, blank=True)
    latency_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
