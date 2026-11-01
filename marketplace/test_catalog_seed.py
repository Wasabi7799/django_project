from django.test import TestCase
from rest_framework.test import APIClient
from .models import Category, District, Listing
from .management.commands.seed_catalog import seed, missing_options
from .serializers import CATALOG


class CatalogSeedTests(TestCase):
    def test_seed_preserves_existing_values_and_is_repeatable(self):
        category = Category.objects.create(slug='housing', name_en='Custom housing', name_zh='自訂名稱')
        seed(); seed()
        category.refresh_from_db()
        self.assertEqual(category.name_en, 'Custom housing')
        self.assertEqual(Category.objects.filter(parent__isnull=True).count(), 8)
        self.assertEqual(Category.objects.filter(parent__isnull=False).count(), len(CATALOG['categories']))
        self.assertEqual(District.objects.count(), len(CATALOG['districts']))
        self.assertEqual(missing_options(), {'main':0, 'subcategories':0, 'districts':0})
        self.assertEqual(Listing.objects.count(), 0)

    def test_draft_and_publish_with_frontend_payload_after_seed(self):
        seed()
        client = APIClient()
        result = client.post('/api/auth/register/', {'display_name':'Seed Test', 'email':'seed@example.com', 'password':'SeedCatalog2874!'},format='json')
        client.credentials(HTTP_AUTHORIZATION='Bearer '+result.data['access'])
        for status in ['draft', 'active']:
            # Match app.py's real payload, including string-encoded numbers/booleans.
            payload = {'category':'community','sub':'activities','title':'Catalog test listing',
                       'description':'Created from frontend-shaped payload','district':CATALOG['districts'][0],
                       'price':'1200','negotiable':'false','status':status,'contact_method':'message','show_email':'false'}
            response = client.post('/api/listings/', payload, format='json')
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(response.data['status'], status)
