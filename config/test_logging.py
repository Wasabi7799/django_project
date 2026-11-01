import io
import logging
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient


class ProductionErrorLoggingTests(TestCase):
    @override_settings(DEBUG=False)
    def test_registration_failure_reaches_console_without_sensitive_data(self):
        logger = logging.getLogger('django.request')
        handler = next(h for h in logger.handlers if isinstance(h, logging.StreamHandler))
        output = io.StringIO()
        original = handler.setStream(output)
        client = APIClient()
        client.raise_request_exception = False
        try:
            with patch('marketplace.views.tokens', side_effect=RuntimeError('SECRET_PASSWORD SECRET_TOKEN')):
                response = client.post('/api/auth/register/', {
                    'email': 'private-account@example.com',
                    'password': 'LoggingTest2874!', 'display_name': 'Private Name',
                }, format='json')
            self.assertEqual(response.status_code, 500)
        finally:
            handler.setStream(original)
        log = output.getvalue()
        self.assertIn('path=/api/auth/register/', log)
        self.assertIn('status=500', log)
        self.assertIn('exception=RuntimeError', log)
        self.assertIn('in post', log)
        for secret in ['SECRET_PASSWORD', 'SECRET_TOKEN', 'private-account@example.com', 'LoggingTest2874!', 'Private Name']:
            self.assertNotIn(secret, log)
