"""Align migration state with legacy databases that already have created_at.

Keep an existing column and its timestamps intact. Fresh installations get the
column through Django's schema editor. Reversal intentionally preserves data.
"""
from django.db import migrations, models
from django.utils import timezone


def ensure_created_at(apps, schema_editor):
    profile = apps.get_model('marketplace', 'UserProfile')
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        columns = connection.introspection.get_table_description(cursor, profile._meta.db_table)
    if 'created_at' in {column.name for column in columns}:
        return
    field = models.DateTimeField(default=timezone.now, editable=False)
    field.set_attributes_from_name('created_at')
    field.model = profile
    schema_editor.add_field(profile, field)


class Migration(migrations.Migration):
    dependencies = [('marketplace', '0001_initial')]
    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunPython(ensure_created_at, migrations.RunPython.noop)],
            state_operations=[migrations.AddField(
                model_name='userprofile', name='created_at',
                field=models.DateTimeField(default=timezone.now, editable=False),
            )],
        ),
    ]
