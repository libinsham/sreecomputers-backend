from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="companysettings",
            name="logo",
            field=models.ImageField(blank=True, null=True, upload_to="company/logos/"),
        ),
        migrations.AddField(
            model_name="companysettings",
            name="upi_id",
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name="companysettings",
            name="upi_payee_name",
            field=models.CharField(blank=True, max_length=100),
        ),
    ]
