import secrets

from django.db import migrations, models

import conversations.models


def fill_tokens(apps, schema_editor):
    R = apps.get_model("conversations", "ConversationRecipient")
    for r in R.objects.filter(portal_token__isnull=True).iterator():
        r.portal_token = secrets.token_urlsafe(24)
        r.save(update_fields=["portal_token"])


class Migration(migrations.Migration):
    dependencies = [("conversations", "0001_initial")]

    operations = [
        migrations.AddField(model_name="conversationrecipient", name="portal_token",
                            field=models.CharField(max_length=64, null=True, editable=False)),
        migrations.RunPython(fill_tokens, migrations.RunPython.noop),
        migrations.AlterField(model_name="conversationrecipient", name="portal_token",
                              field=models.CharField(default=conversations.models.new_portal_token, editable=False, max_length=64, unique=True)),
    ]
