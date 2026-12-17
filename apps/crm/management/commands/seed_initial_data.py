from django.core.management.base import BaseCommand
from django.utils.text import slugify

from apps.crm.models import LeadSource


DEFAULT_SOURCES = ["Website", "Meta Lead Ads", "Walk-in", "Phone", "Referral", "Email", "Other"]


class Command(BaseCommand):
    help = "Create the standard Sree Computers lead sources without duplicating existing records."

    def handle(self, *args, **options):
        created = 0
        for name in DEFAULT_SOURCES:
            _, was_created = LeadSource.objects.get_or_create(
                slug=slugify(name), defaults={"name": name, "is_active": True}
            )
            created += int(was_created)
        self.stdout.write(self.style.SUCCESS(f"Lead sources ready. Created {created} new source(s)."))
