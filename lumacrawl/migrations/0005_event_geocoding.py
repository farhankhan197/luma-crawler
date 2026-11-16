from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("lumacrawl", "0004_instagrampost")]

    operations = [
        migrations.AddField(
            model_name="event",
            name="geocoded_address",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="event",
            name="geocoded_venue_name",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AddField(
            model_name="event",
            name="geocoding_source",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="event",
            name="geocoding_payload",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="event",
            name="geocoded_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="event",
            name="geocoded_lat",
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="event",
            name="geocoded_lng",
            field=models.FloatField(blank=True, null=True),
        ),
    ]
