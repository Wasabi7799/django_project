from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Feedback


class FeedbackApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.payload = {
            'name': 'Test User',
            'student_id': 'B12345678',
            'group_number': 3,
            'feedback_type': 'suggestion',
            'rating': 9,
            'content': 'The listing filters are easy to use.',
        }

    def test_anonymous_user_can_submit_feedback(self):
        response = self.client.post('/api/feedback/', self.payload, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['name'], 'Test User')
        self.assertEqual(response.data['status'], 'pending')
        self.assertIsNone(Feedback.objects.get().user_id)

    def test_authenticated_user_feedback_is_linked_to_account(self):
        user = get_user_model().objects.create_user('member@example.com', password='TestPassword4826!')
        self.client.force_authenticate(user)

        response = self.client.post('/api/feedback/', self.payload, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Feedback.objects.get().user_id, user.pk)

    def test_feedback_validation_rejects_invalid_rating_and_type(self):
        invalid_rating = {**self.payload, 'rating': 11}
        response = self.client.post('/api/feedback/', invalid_rating, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('rating', response.data)

        invalid_type = {**self.payload, 'feedback_type': 'unknown'}
        response = self.client.post('/api/feedback/', invalid_type, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('feedback_type', response.data)

    def test_anonymous_user_cannot_list_feedback(self):
        response = self.client.get('/api/feedback/')

        self.assertEqual(response.status_code, 401, response.data)

    def test_regular_user_sees_only_own_feedback_and_staff_sees_all(self):
        User = get_user_model()
        owner = User.objects.create_user('owner@example.com', password='TestPassword4826!')
        other = User.objects.create_user('other@example.com', password='TestPassword4826!')
        staff = User.objects.create_user('staff@example.com', password='TestPassword4826!', is_staff=True)
        Feedback.objects.create(user=owner, **self.payload)
        Feedback.objects.create(user=other, **{**self.payload, 'name': 'Other User'})

        self.client.force_authenticate(owner)
        response = self.client.get('/api/feedback/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['name'], 'Test User')

        self.client.force_authenticate(staff)
        response = self.client.get('/api/feedback/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data), 2)
