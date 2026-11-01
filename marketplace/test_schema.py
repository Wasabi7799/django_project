from importlib import import_module
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from .models import Category, District, Listing, UserProfile, Favorite, Message, Notification, Report, BrowsingHistory
from .management.commands.audit_schema import audit


class SchemaAndAdminDeletionTests(TestCase):
    def test_schema_adoption_is_read_only_and_matches_final_models(self):
        migration = import_module('marketplace.migrations.0003_adopt_existing_relations')
        with self.assertNumQueries(0):
            self.assertEqual(migration.Migration.operations[0].state_operations, migration.STATE)
        # Every query executed by this verifier must be metadata SELECT/PRAGMA only.
        queries = []
        def inspect(execute, sql, params, many, context):
            queries.append(sql)
            self.assertTrue(sql.lstrip().upper().startswith(('SELECT', 'PRAGMA', 'SAVEPOINT', 'RELEASE SAVEPOINT')), sql)
            return execute(sql, params, many, context)
        with connection.execute_wrapper(inspect):
            migration.verify_existing_schema(apps, type('Editor', (), {'connection': connection})())
        self.assertTrue(queries)
        report = audit(connection)
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['external_relations'], [])

    def test_admin_user_deletion_handles_all_related_models(self):
        User = get_user_model()
        admin = User.objects.create_superuser('admin', 'admin@example.com', 'AdminTest4826!')
        seller = User.objects.create_user('seller')
        buyer = User.objects.create_user('buyer')
        UserProfile.objects.create(user=seller, display_name='Seller')
        category = Category.objects.create(slug='housing', name_en='Housing', name_zh='住居')
        sub = Category.objects.create(parent=category, slug='apts-housing', name_en='Apartment', name_zh='公寓')
        district = District.objects.create(name_zh='大安區', name_en='Daan')
        listing = Listing.objects.create(seller=seller, category=category, subcategory=sub, district=district,
                                         title='Deletion test', description='Retain other users and categories', price=12000)
        Favorite.objects.create(user=buyer, listing=listing)
        Message.objects.create(sender=buyer, recipient=seller, listing=listing, body='Hello')
        notification = Notification.objects.create(user=buyer, listing=listing, title='Notice')
        Report.objects.create(reporter=buyer, listing=listing, reason='spam')
        BrowsingHistory.objects.create(user=buyer, listing=listing)
        self.client.force_login(admin)
        url = f'/admin/auth/user/{seller.pk}/delete/'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post(url, {'post':'yes'}).status_code, 302)
        self.assertFalse(User.objects.filter(pk=seller.pk).exists())
        for model in [UserProfile, Listing, Favorite, Message, Report, BrowsingHistory]:
            self.assertEqual(model.objects.count(), 0)
        notification.refresh_from_db()
        self.assertIsNone(notification.listing_id)
        self.assertTrue(User.objects.filter(pk=buyer.pk).exists())
        self.assertEqual(Category.objects.count(), 2)
