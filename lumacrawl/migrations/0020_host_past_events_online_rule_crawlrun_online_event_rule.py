from django.db import migrations, models


def set_initial_online_rules(apps, schema_editor):
    Host = apps.get_model("lumacrawl", "Host")
    CrawlRun = apps.get_model("lumacrawl", "CrawlRun")

    # All hosts marked complete after Batch 3 and past event flagging conform to 'strict'
    Host.objects.filter(past_events_complete=True).update(past_events_online_rule="strict")

    # Run #28 ran under strict online rule; prior runs used host_based
    CrawlRun.objects.filter(pk__lt=28).update(online_event_rule="host_based")
    CrawlRun.objects.filter(pk__gte=28).update(online_event_rule="strict")


def reverse_initial_online_rules(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('lumacrawl', '0019_event_is_out_of_scope'),
    ]

    operations = [
        migrations.AddField(
            model_name='host',
            name='past_events_online_rule',
            field=models.CharField(
                blank=True,
                choices=[
                    ('strict', 'Strict India timezone only (Asia/Kolkata or Asia/Calcutta)'),
                    ('host_based', 'Host-based (India timezone or host is India-based)'),
                ],
                db_index=True,
                default=None,
                help_text="Online-event rule under which past events were last fully swept ('strict' or 'host_based').",
                max_length=20,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name='crawlrun',
            name='online_event_rule',
            field=models.CharField(
                choices=[
                    ('strict', 'Strict India timezone only (Asia/Kolkata or Asia/Calcutta)'),
                    ('host_based', 'Host-based (India timezone or host is India-based)'),
                ],
                db_index=True,
                default='strict',
                help_text='Active online event rule for this run: strict or host_based.',
                max_length=20,
            ),
        ),
        migrations.RunPython(
            set_initial_online_rules,
            reverse_code=reverse_initial_online_rules,
        ),
    ]
