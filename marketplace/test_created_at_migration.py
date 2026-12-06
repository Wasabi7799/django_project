from datetime import datetime, timezone
import unittest

from django.conf import settings
from django.db import connection, models
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


@unittest.skipIf(
    settings.MIGRATION_MODULES.get('marketplace') is None,
    'Migration tests need real migration modules; config.schema_test_settings disables them.',
)
class ProfileCreatedAtMigrationTests(TransactionTestCase):
    old_target = [('marketplace', '0001_initial')]
    new_target = [('marketplace', '0002_userprofile_created_at')]

    def setUp(self):
        executor = MigrationExecutor(connection)
        latest_profile = executor.loader.project_state(self.new_target).apps.get_model('marketplace', 'UserProfile')
        executor.migrate(self.old_target)
        # Reverse is deliberately non-destructive; remove only in the isolated test DB.
        with connection.schema_editor() as editor:
            editor.remove_field(latest_profile, latest_profile._meta.get_field('created_at'))
        self.old_apps = executor.loader.project_state(self.old_target).apps

    def tearDown(self):
        MigrationExecutor(connection).migrate(self.new_target)
        super().tearDown()

    def seed_old_profile(self):
        user = self.old_apps.get_model('auth', 'User').objects.create(username='migration-test')
        profile = self.old_apps.get_model('marketplace', 'UserProfile').objects.create(user_id=user.pk, display_name='Existing')
        return profile.pk

    def migrate(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.new_target)
        return executor.loader.project_state(self.new_target).apps.get_model('marketplace', 'UserProfile')

    def test_missing_column_is_added_and_existing_rows_are_backfilled(self):
        pk = self.seed_old_profile()
        profile = self.migrate().objects.get(pk=pk)
        self.assertIsNotNone(profile.created_at)
        self.assertEqual(profile.display_name, 'Existing')

    def test_legacy_column_and_timestamp_are_preserved(self):
        pk = self.seed_old_profile()
        old_profile = self.old_apps.get_model('marketplace', 'UserProfile')
        recorded = datetime(2020, 1, 2, tzinfo=timezone.utc)
        field = models.DateTimeField(default=lambda: recorded)
        field.set_attributes_from_name('created_at')
        field.model = old_profile
        with connection.schema_editor() as editor:
            editor.add_field(old_profile, field)
        profile = self.migrate().objects.get(pk=pk)
        self.assertEqual(profile.created_at, recorded)
        self.assertEqual(profile.display_name, 'Existing')
