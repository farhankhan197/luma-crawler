import json
from pathlib import Path

from django.db import migrations, models


def _legacy_post_statuses():
    path = Path(__file__).with_name("legacy_instagram_post_statuses.json")
    rows = json.loads(path.read_text(encoding="utf-8"))
    if len(rows) != 53 or len({row["id"] for row in rows}) != 53:
        raise RuntimeError("Expected exactly 53 unique recorded legacy Instagram post IDs.")
    return {int(row["id"]): row["status"] for row in rows}


def apply_status_updates(apps, schema_editor):
    Event = apps.get_model("lumacrawl", "Event")
    InstagramPost = apps.get_model("lumacrawl", "InstagramPost")
    database = schema_editor.connection.alias
    saved_statuses = _legacy_post_statuses()

    existing = dict(
        InstagramPost.objects.using(database)
        .filter(pk__in=saved_statuses)
        .values_list("pk", "status")
    )
    if existing and set(existing) != set(saved_statuses):
        raise RuntimeError("Only some recorded legacy Instagram posts exist; refusing partial migration.")
    if any(existing[post_id] != status for post_id, status in saved_statuses.items() if post_id in existing):
        raise RuntimeError("A recorded legacy Instagram post changed status; refusing to overwrite it.")
    if existing:
        InstagramPost.objects.using(database).filter(pk__in=saved_statuses).update(status="draft")

    Event.objects.using(database).exclude(description="").update(description_status="present")
    Event.objects.using(database).filter(description="").update(description_status="blank")


def restore_legacy_post_statuses(apps, schema_editor):
    InstagramPost = apps.get_model("lumacrawl", "InstagramPost")
    database = schema_editor.connection.alias
    for post_id, status in _legacy_post_statuses().items():
        InstagramPost.objects.using(database).filter(pk=post_id).update(status=status)


class Migration(migrations.Migration):

    dependencies = [
        ('lumacrawl', '0005_event_geocoding'),
    ]

    operations = [
        migrations.AddField(
            model_name='event',
            name='description_status',
            field=models.CharField(choices=[('present', 'Present'), ('blank', 'Blank'), ('confirmed_empty', 'Confirmed empty')], db_index=True, default='blank', max_length=20),
        ),
        migrations.AlterField(
            model_name='instagrampost',
            name='status',
            field=models.CharField(choices=[('draft', 'Draft'), ('scheduled', 'Scheduled'), ('published', 'Published'), ('failed', 'Failed')], db_index=True, default='scheduled', max_length=20),
        ),
        migrations.RunPython(apply_status_updates, restore_legacy_post_statuses),
    ]
