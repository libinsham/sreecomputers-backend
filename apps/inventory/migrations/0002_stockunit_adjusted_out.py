from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="stockunit",
            name="status",
            field=models.CharField(
                choices=[
                    ("available", "Available"),
                    ("reserved", "Reserved"),
                    ("sold", "Sold"),
                    ("returned", "Returned"),
                    ("damaged", "Damaged"),
                    ("adjusted_out", "Adjusted out"),
                ],
                db_index=True,
                default="available",
                max_length=12,
            ),
        ),
    ]
