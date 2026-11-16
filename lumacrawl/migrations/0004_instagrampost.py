from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("lumacrawl", "0003_host_event_attended_count_host_event_hosted_count_and_more")]

    operations = [
        migrations.CreateModel(
            name="InstagramPost",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("caption", models.TextField()),
                ("scheduled_at", models.DateTimeField(db_index=True)),
                ("status", models.CharField(choices=[("scheduled", "Scheduled"), ("published", "Published"), ("failed", "Failed")], db_index=True, default="scheduled", max_length=20)),
                ("instagram_media_id", models.CharField(blank=True, max_length=100)),
                ("last_error", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("event", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="instagram_post", to="lumacrawl.event")),
            ],
            options={"ordering": ["scheduled_at", "id"]},
        ),
    ]
