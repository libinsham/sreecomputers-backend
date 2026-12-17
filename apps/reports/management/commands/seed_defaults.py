from django.core.management.base import BaseCommand
from apps.crm.models import LeadSource

class Command(BaseCommand):
    help = "Create the default lead sources used by the CRM."
    def handle(self, *args, **options):
        for name, slug in [("Website", "website"), ("Walk-in", "walk-in"), ("Referral", "referral"),
                           ("Phone", "phone"), ("Meta Lead Ads", "meta-lead-ads"), ("Other", "other")]:
            LeadSource.objects.get_or_create(slug=slug, defaults={"name": name})
        self.stdout.write(self.style.SUCCESS("Default lead sources are ready."))
