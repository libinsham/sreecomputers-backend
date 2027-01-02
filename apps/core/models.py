from django.db import models
from django.db.models import Q


class CompanySettings(models.Model):
    """Singleton (pk=1): the supplier details used on every sales document."""

    legal_name = models.CharField(max_length=200, blank=True)
    trade_name = models.CharField(max_length=200, blank=True)
    gst_registered = models.BooleanField(default=True, help_text="Off = bills of supply with no GST")
    gstin = models.CharField(max_length=15, blank=True)
    state_code = models.CharField(max_length=2, blank=True, help_text="GST state code of the registered place of business")
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    payment_terms_days = models.PositiveSmallIntegerField(default=0, help_text="Default days from issue to due date")
    invoice_terms = models.TextField(blank=True)
    bank_details = models.TextField(blank=True)
    # Uploaded once in Business Settings and reused on sales documents.
    logo = models.ImageField(upload_to="company/logos/", blank=True, null=True)
    # UPI details are optional. When configured, invoice PDFs include an
    # invoice-specific UPI QR code containing that invoice's payable amount.
    upi_id = models.CharField(max_length=100, blank=True)
    upi_payee_name = models.CharField(max_length=100, blank=True)
    # Existing merchant QR image (optional); printed on invoice PDFs when uploaded.
    upi_qr_code = models.ImageField(upload_to="company/upi/", blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "company settings"
        constraints = [models.CheckConstraint(condition=Q(pk=1), name="company_settings_singleton")]

    def __str__(self):
        return self.legal_name or "Company settings (not configured)"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]

    @property
    def is_ready_for_billing(self):
        if not (self.legal_name and self.state_code):
            return False
        return bool(self.gstin) if self.gst_registered else True


class NumberSequence(models.Model):
    """Last number issued per document kind and financial year. Only ever incremented."""

    kind = models.CharField(max_length=20)
    fy_start = models.PositiveSmallIntegerField(help_text="Calendar year in which the financial year starts")
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["kind", "fy_start"], name="one_sequence_per_kind_and_year")]

    def __str__(self):
        return f"{self.kind} {self.fy_start}: {self.last_number}"
