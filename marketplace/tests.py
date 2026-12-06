from django.test import TestCase
from rest_framework.test import APIClient
from .models import Listing
import ast
from pathlib import Path
from types import SimpleNamespace


class MarketplaceFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.password = 'IndependentTest4826!'
        from .models import Category, District
        parent, _ = Category.objects.get_or_create(parent=None, slug='housing', defaults={'name_en':'housing','name_zh':'住居'})
        Category.objects.get_or_create(parent=parent, slug='apts-housing', defaults={'name_en':'apartments','name_zh':'公寓出租'})
        District.objects.get_or_create(name_zh='大安區', defaults={'name_en':'Daan'})

    def account(self, email):
        response = self.client.post('/api/auth/register/', {'email':email, 'password':self.password, 'display_name':'Test'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        from .models import UserProfile
        self.assertIsNotNone(UserProfile.objects.get(user_id=response.data['user']['id']).created_at)
        return response.data

    def auth(self, data): self.client.credentials(HTTP_AUTHORIZATION='Bearer '+data['access'])

    def test_publish_favorite_message_report_and_owner_permissions(self):
        seller = self.account('seller@example.com'); self.auth(seller)
        response = self.client.post('/api/listings/', {
            'category':'housing', 'sub':'apts-housing', 'district':'大安區',
            'title':'Test apartment', 'description':'Near the metro station', 'price':12000,
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        listing_id = response.data['id']; url=f'/api/listings/{listing_id}/'
        buyer = self.account('buyer@example.com'); self.auth(buyer)
        self.assertEqual(self.client.patch(url, {'title':'Not mine'}, format='json').status_code,403)
        self.assertEqual(self.client.delete(url).status_code,403)
        self.assertEqual(self.client.post(url+'favorite/').status_code,200)
        self.assertEqual(len(self.client.get('/api/favorites/').data),1)
        self.assertEqual(self.client.post('/api/messages/', {'listing_id':listing_id,'body':'Is this available?'},format='json').status_code,201)
        self.assertEqual(self.client.post(url+'report/', {'reason':'spam'},format='json').status_code,201)
        self.assertEqual(self.client.post(url+'report/', {'reason':'spam'},format='json').status_code,429)
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(len(self.client.get('/api/history/').data),1)
        self.auth(seller)
        self.assertEqual(len(self.client.get('/api/notifications/').data),1)
        self.assertEqual(self.client.post(url+'mark_sold/').status_code,200)
        self.assertEqual(self.client.delete(url).status_code,204)

    def test_auth_refresh_logout_and_settings(self):
        data=self.account('auth@example.com')
        result=self.client.post('/api/auth/login/',{'email':'auth@example.com','password':self.password},format='json')
        self.assertEqual(result.status_code,200)
        self.auth(result.data)
        self.assertEqual(self.client.get('/api/auth/me/').status_code,200)
        self.assertEqual(self.client.patch('/api/settings/',{'display_name':'Updated'},format='json').data['display_name'],'Updated')
        refresh=self.client.post('/api/auth/refresh/',{'refresh':result.data['refresh']},format='json')
        self.assertEqual(refresh.status_code,200)
        self.assertIn('refresh',refresh.data)
        self.assertEqual(self.client.post('/api/auth/logout/',{'refresh':refresh.data['refresh']},format='json').status_code,204)
        self.assertEqual(self.client.post('/api/auth/refresh/',{'refresh':refresh.data['refresh']},format='json').status_code,401)

    def test_catalog_validation_and_draft_privacy(self):
        data=self.account('draft@example.com'); self.auth(data)
        payload={'category':'housing','sub':'apts-housing','district':'大安區','title':'Draft listing','description':'Draft description','status':'draft'}
        self.assertEqual(self.client.post('/api/listings/',payload,format='json').status_code,201)
        self.assertEqual(self.client.get('/api/my-listings/').data['count'],1)
        self.client.credentials()
        self.assertEqual(self.client.get('/api/listings/').data['count'],0)
        self.assertEqual(self.client.get('/api/announcements/').status_code,200)
        self.assertEqual(len(self.client.get('/api/categories/?main=1').data),8)
        self.assertEqual(self.client.post('/api/listings/',payload,format='json').status_code,401)
        self.auth(data); payload['sub']='invalid'
        self.assertEqual(self.client.post('/api/listings/',payload,format='json').status_code,400)

    def test_frontend_connection_functions_against_real_django_views(self):
        """Execute the actual frontend client functions, routing transport to Django's test client."""
        source = Path(__file__).resolve().parents[2] / 'Interface_design' / 'app.py'
        functions = {'api_base_url', 'api_enabled', 'api_items', 'api_listing', 'api_request', 'remote_listings'}
        tree = ast.parse(source.read_text(encoding='utf-8'))
        module = ast.Module(body=[node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in functions], type_ignores=[])
        state = {'access_token': None, 'refresh_token': None}
        errors = []

        def transport(method, url, **kwargs):
            from urllib.parse import urlsplit
            auth = kwargs.get('headers', {}).get('Authorization')
            self.client.credentials(**({'HTTP_AUTHORIZATION':auth} if auth else {}))
            data = kwargs.get('json', kwargs.get('params', {}))
            response = self.client.generic(method.upper(), urlsplit(url).path,
                data=__import__('json').dumps(data) if method.upper() != 'GET' else b'',
                content_type='application/json') if method.upper() != 'GET' else self.client.get(urlsplit(url).path, data)
            return SimpleNamespace(status_code=response.status_code, ok=response.status_code < 400,
                                   headers={'content-type':'application/json'}, json=lambda:response.data)

        namespace = {'st':SimpleNamespace(secrets={'API_BASE_URL':'http://testserver/api'}, session_state=state, error=errors.append),
                     'os':__import__('os'), 'requests':SimpleNamespace(request=transport, post=lambda url, **kw:transport('POST',url,**kw), RequestException=RuntimeError), 't':lambda key:key}
        exec(compile(module, str(source), 'exec'), namespace)
        call = namespace['api_request']
        registered = call('POST','auth/register/',payload={'email':'frontend@example.com','password':self.password,'display_name':'Frontend'})
        self.assertIsNotNone(registered)
        state.update(access_token=registered['access'], refresh_token=registered['refresh'])
        created = call('POST','listings/',payload={'category':'housing','sub':'apts-housing','district':'大安區',
                     'title':'Frontend listing','description':'Created using frontend functions','price':12000})
        self.assertIsNotNone(created, state.get('api_error'))
        rows = namespace['remote_listings'](category='housing')
        self.assertEqual(rows[0]['id'], created['id'])
        self.assertEqual(rows[0]['seller'], 'Frontend')
        from django.contrib.auth import get_user_model
        from .models import Category, District
        seller = get_user_model().objects.get(email='frontend@example.com')
        category = Category.objects.get(parent__isnull=True, slug='housing')
        subcategory = Category.objects.get(parent=category, slug='apts-housing')
        district = District.objects.get(name_zh='大安區')
        at_ceiling = Listing.objects.create(
            seller=seller, category=category, subcategory=subcategory, district=district,
            title='At filter ceiling', description='Stored sample at the price ceiling',
            price=20000000,
        )
        above_ceiling = Listing.objects.create(
            seller=seller, category=category, subcategory=subcategory, district=district,
            title='Above filter ceiling', description='Stored sample above the price ceiling',
            price=20000001,
        )
        capped_rows = namespace['remote_listings'](category='housing', high=20000000)
        self.assertEqual(
            {row['id'] for row in capped_rows},
            {created['id'], str(at_ceiling.id)},
        )
        below_rows = namespace['remote_listings'](category='housing', high=19999999)
        self.assertEqual([row['id'] for row in below_rows], [created['id']])
        self.assertNotIn(str(above_ceiling.id), {row['id'] for row in capped_rows})
        state['access_token'] = 'expired-token'
        previous_refresh = state['refresh_token']
        self.assertIsNotNone(call('GET','auth/me/'))
        self.assertNotEqual(state['access_token'], 'expired-token')
        self.assertEqual(errors, [])

    def test_invalid_image_is_rejected(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.auth(self.account('image@example.com'))
        payload={'category':'housing','sub':'apts-housing','district':'大安區','title':'Image test',
                 'description':'Invalid image upload', 'cover_image':SimpleUploadedFile('fake.jpg',b'not an image',content_type='image/jpeg')}
        self.assertEqual(self.client.post('/api/listings/',payload,format='multipart').status_code,400)

    def test_valid_image_upload_is_saved_returned_and_served(self):
        import io
        from urllib.parse import urlsplit
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        self.auth(self.account('photo@example.com'))
        image_bytes = io.BytesIO()
        Image.new('RGB', (32, 24), color='red').save(image_bytes, format='PNG')
        payload = {
            'category': 'housing', 'sub': 'apts-housing', 'district': '大安區',
            'title': 'Photo listing', 'description': 'A valid image is attached',
            'cover_image': SimpleUploadedFile(
                'cover.png', image_bytes.getvalue(), content_type='image/png'
            ),
        }
        response = self.client.post('/api/listings/', payload, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data['cover_image'])

        listing = Listing.objects.get(pk=response.data['id'])
        self.addCleanup(lambda: listing.cover_image.delete(save=False))
        image_response = self.client.get(urlsplit(response.data['cover_image']).path)
        try:
            self.assertEqual(image_response.status_code, 200)
            self.assertEqual(image_response['Content-Type'], 'image/jpeg')
        finally:
            image_response.close()
