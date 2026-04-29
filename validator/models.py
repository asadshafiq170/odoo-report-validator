from django.db import models


class ValidationRun(models.Model):
    """A single validation run for one report config."""

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("running", "Running"),
        ("pass", "Pass"),
        ("fail", "Fail"),
        ("error", "Error"),
    ]

    MODE_CHOICES = [
        ("mock", "Mock data"),
        ("upload", "CSV upload"),
        ("live", "Live Odoo (XML-RPC)"),
    ]

    report_name = models.CharField(max_length=200)
    config_key = models.CharField(max_length=100)
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default="mock")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    rows_compared = models.IntegerField(default=0)
    mismatches = models.IntegerField(default=0)
    missing_in_report = models.IntegerField(default=0)
    extra_in_report = models.IntegerField(default=0)

    summary = models.JSONField(default=dict, blank=True)
    artifact_path = models.CharField(max_length=500, blank=True, default="")
    error_message = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.report_name} — {self.status} ({self.started_at:%Y-%m-%d %H:%M})"

    @property
    def duration_ms(self):
        if not self.finished_at:
            return None
        return int((self.finished_at - self.started_at).total_seconds() * 1000)


class RunStep(models.Model):
    """One step inside a validation run, used to show live progress."""

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("running", "Running"),
        ("done", "Done"),
        ("error", "Error"),
    ]

    run = models.ForeignKey(ValidationRun, related_name="steps", on_delete=models.CASCADE)
    order = models.IntegerField()
    name = models.CharField(max_length=200)
    description = models.CharField(max_length=500, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    detail = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return f"#{self.order} {self.name} ({self.status})"
