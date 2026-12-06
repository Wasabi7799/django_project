import uuid
from datetime import datetime, timezone

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import PageFeedback, UIEvent


def event_payload(**overrides):
    payload = {
        'event_id': str(uuid.uuid4()),
        'session_id': 'session-abc-123',
        'seq': 1,
        'event_type': 'page_view',
        'page_id': 'home',
        'target_id': '',
        'occurred_at': datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc).isoformat(),
        'ui_version': 'hw2-v1',
        'test_phase': 'self_test',
        'data': {},
    }
    payload.update(overrides)
    return payload


class EventIngestApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_anonymous_can_send_single_event(self):
        payload = event_payload()
        response = self.client.post('/api/events/', payload, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['created'], 1)
        self.assertEqual(response.data['duplicates'], 0)
        self.assertEqual(UIEvent.objects.count(), 1)
        event = UIEvent.objects.get()
        self.assertEqual(event.page_id, 'home')
        self.assertIsNone(event.user_id)

    def test_duplicate_event_id_is_not_written_twice(self):
        payload = event_payload()
        first = self.client.post('/api/events/', payload, format='json')
        second = self.client.post('/api/events/', [payload], format='json')

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data['created'], 0)
        self.assertEqual(second.data['duplicates'], 1)
        self.assertEqual(UIEvent.objects.count(), 1)

    def test_batch_creates_each_event_and_returns_ids(self):
        payload = {'events': [event_payload(seq=1), event_payload(seq=2), event_payload(seq=3)]}
        response = self.client.post('/api/events/', payload, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['created'], 3)
        self.assertEqual(len(response.data['ids']), 3)
        self.assertEqual(UIEvent.objects.count(), 3)

    def test_authenticated_event_is_linked_to_user(self):
        user = get_user_model().objects.create_user('event-user@example.com', password='x')
        self.client.force_authenticate(user=user)

        response = self.client.post('/api/events/', event_payload(), format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(UIEvent.objects.get().user_id, user.id)

    def test_missing_required_field_is_rejected(self):
        payload = event_payload()
        del payload['page_id']
        response = self.client.post('/api/events/', payload, format='json')

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(UIEvent.objects.count(), 0)

    def test_unknown_event_type_is_rejected(self):
        response = self.client.post('/api/events/', event_payload(event_type='hack'), format='json')

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(UIEvent.objects.count(), 0)

    def test_non_object_data_is_rejected(self):
        response = self.client.post('/api/events/', event_payload(data=[1, 2]), format='json')

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(UIEvent.objects.count(), 0)

    def test_batch_over_limit_is_rejected(self):
        payload = {'events': [event_payload(seq=i) for i in range(101)]}
        response = self.client.post('/api/events/', payload, format='json')

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(UIEvent.objects.count(), 0)


class PageFeedbackApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.payload = {
            'page_id': 'listing',
            'rating': 'like',
            'comment': 'The filters are easy to use.',
            'session_id': 'session-abc-123',
            'name': 'Visitor',
            'group_number': 4,
        }

    def test_anonymous_can_submit_like(self):
        response = self.client.post('/api/page-feedback/', self.payload, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['rating'], 'like')
        self.assertIsNone(PageFeedback.objects.get().user_id)

    def test_dislike_with_comment_is_saved(self):
        response = self.client.post(
            '/api/page-feedback/',
            {**self.payload, 'rating': 'dislike', 'comment': 'Search results were confusing.'},
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(PageFeedback.objects.get().rating, 'dislike')

    def test_blank_comment_is_rejected(self):
        response = self.client.post('/api/page-feedback/', {**self.payload, 'comment': '   '}, format='json')

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(PageFeedback.objects.count(), 0)

    def test_overlong_comment_is_rejected(self):
        response = self.client.post('/api/page-feedback/', {**self.payload, 'comment': 'x' * 2001}, format='json')

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(PageFeedback.objects.count(), 0)

    def test_invalid_rating_is_rejected(self):
        response = self.client.post('/api/page-feedback/', {**self.payload, 'rating': 'meh'}, format='json')

        self.assertEqual(response.status_code, 400, response.data)

    def test_anonymous_cannot_list_page_feedback(self):
        self.assertEqual(self.client.get('/api/page-feedback/').status_code, 401)

    def test_staff_can_read_all_page_feedback(self):
        PageFeedback.objects.create(page_id='home', rating='like', comment='great')
        staff = get_user_model().objects.create_user(
            'staff@example.com', password='x', is_staff=True
        )
        self.client.force_authenticate(user=staff)

        response = self.client.get('/api/page-feedback/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)


class AnalyticsSummaryApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        analytics_user = get_user_model().objects.create_user(
            'analytics-user', email='test@gmail.com', password='test-password'
        )
        self.client.force_authenticate(user=analytics_user)
        self.base = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)

        def make(event_type, page_id, seq, data=None, occurred_at=None):
            return UIEvent.objects.create(
                event_id=uuid.uuid4(),
                session_id='session-1',
                seq=seq,
                event_type=event_type,
                page_id=page_id,
                occurred_at=occurred_at or self.base,
                data=data or {},
            )

        make('page_view', 'home', 1)
        make('page_view', 'listing', 2)
        make('nav_click', 'home', 3)
        make('page_duration', 'home', 4, {'visible_ms': 12000})
        make('page_duration', 'home', 5, {'visible_ms': 18000})
        make('page_duration', 'listing', 6, {'visible_ms': 30000})
        make('page_duration', 'listing', 7, {'visible_ms': 999999999})
        PageFeedback.objects.create(page_id='home', rating='like', comment='nice')
        PageFeedback.objects.create(page_id='home', rating='dislike', comment='slow')
        PageFeedback.objects.create(page_id='listing', rating='like', comment='useful')

    def test_totals_and_grouping(self):
        response = self.client.get('/api/analytics/summary/')

        self.assertEqual(response.status_code, 200, response.data)
        totals = response.data['totals']
        self.assertEqual(totals['events'], 7)
        self.assertEqual(totals['sessions'], 1)
        self.assertEqual(totals['page_views'], 2)
        self.assertEqual(totals['likes'], 2)
        self.assertEqual(totals['dislikes'], 1)
        self.assertEqual(totals['feedback'], 3)

        by_type = {row['event_type']: row['count'] for row in response.data['events_by_type']}
        self.assertEqual(by_type['page_view'], 2)
        self.assertEqual(by_type['page_duration'], 4)

    def test_average_visible_time_ignores_outliers(self):
        response = self.client.get('/api/analytics/summary/')

        pages = {row['page_id']: row for row in response.data['pages']}
        self.assertEqual(pages['home']['avg_visible_seconds'], 15.0)
        # The 999999999 ms sample is above the 30 minute cap and is dropped.
        self.assertEqual(pages['listing']['avg_visible_seconds'], 30.0)
        self.assertEqual(pages['listing']['duration_samples'], 1)

    def test_feedback_by_page(self):
        response = self.client.get('/api/analytics/summary/')

        rows = {row['page_id']: row for row in response.data['feedback_by_page']}
        self.assertEqual(rows['home']['like'], 1)
        self.assertEqual(rows['home']['dislike'], 1)
        self.assertEqual(rows['listing']['like'], 1)

    def test_date_range_filters_events(self):
        UIEvent.objects.create(
            event_id=uuid.uuid4(),
            session_id='session-2',
            seq=1,
            event_type='page_view',
            page_id='search',
            occurred_at=datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc),
        )

        response = self.client.get('/api/analytics/summary/?from=2026-12-01&to=2026-12-31')

        totals = response.data['totals']
        self.assertEqual(totals['events'], 7)
        page_ids = {row['page_id'] for row in response.data['pages']}
        self.assertNotIn('search', page_ids)

    def test_invalid_date_is_rejected(self):
        self.assertEqual(self.client.get('/api/analytics/summary/?from=nope').status_code, 400)
        self.assertEqual(
            self.client.get('/api/analytics/summary/?from=2026-12-10&to=2026-12-01').status_code,
            400,
        )

    def test_summary_requires_the_designated_account(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get('/api/analytics/summary/').status_code, 401)

        other_user = get_user_model().objects.create_user(
            'other-user', email='other@example.com', password='test-password'
        )
        self.client.force_authenticate(user=other_user)
        self.assertEqual(self.client.get('/api/analytics/summary/').status_code, 403)

        analytics_user = get_user_model().objects.get(email='test@gmail.com')
        self.client.force_authenticate(user=analytics_user)
        self.assertEqual(self.client.get('/api/analytics/summary/').status_code, 200)

    def test_comments_endpoint_requires_staff(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get('/api/analytics/comments/').status_code, 401)
        user = get_user_model().objects.create_user('plain@example.com', password='x')
        self.client.force_authenticate(user=user)
        self.assertEqual(self.client.get('/api/analytics/comments/').status_code, 403)
        staff = get_user_model().objects.create_user('staff2@example.com', password='x', is_staff=True)
        self.client.force_authenticate(user=staff)
        self.assertEqual(self.client.get('/api/analytics/comments/').status_code, 200)
