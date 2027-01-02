"""Record the margins and gap each service run was produced with.

Replaces the old fit/crop mode: a design now always fills the size it was given,
so the numbers that decide the layout are the four margins and the gap.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("shop", "0010_settings_management"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="servicerun",
            name="fit_mode",
        ),
        migrations.AddField(
            model_name="servicerun",
            name="gap_mm",
            field=models.FloatField(default=2),
        ),
        migrations.AddField(
            model_name="servicerun",
            name="margin_bottom_mm",
            field=models.FloatField(default=4),
        ),
        migrations.AddField(
            model_name="servicerun",
            name="margin_left_mm",
            field=models.FloatField(default=4),
        ),
        migrations.AddField(
            model_name="servicerun",
            name="margin_right_mm",
            field=models.FloatField(default=4),
        ),
        migrations.AddField(
            model_name="servicerun",
            name="margin_top_mm",
            field=models.FloatField(default=4),
        ),
    ]
