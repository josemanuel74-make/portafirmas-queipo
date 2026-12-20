import os
import unittest
from unittest.mock import patch

from actas_email import actas_message, AUTOFIRMA, REPLY_TO
from actas import notify


class ActasEmailTest(unittest.TestCase):
    def test_single(self):
        title, text, html = actas_message(['E_1A'])
        self.assertIn('1 acta pendiente de firma', title)
        for version in (text, html):
            self.assertIn('«Firmar»', version)
            self.assertNotIn('Firmar Todos', version)

    def test_multiple(self):
        title, text, html = actas_message(['B_1C', 'B_1C', '<grupo>'])
        self.assertIn('3 actas', title)
        self.assertIn('&lt;grupo&gt;', html)
        self.assertNotIn('<grupo>', html)
        for version in (text, html):
            for value in ('B_1C (2 actas)', AUTOFIRMA, 'Firmar Todos', '10 minutos'):
                self.assertIn(value, version)

    @patch.dict(os.environ, SMTP_USER='test@example.invalid', SMTP_PASS='fake',
                PUBLIC_BASE_URL='https://example.invalid/')
    @patch('mail_service.smtplib.SMTP')
    def test_multipart(self, smtp):
        self.assertTrue(notify(('t@example.invalid', ['E_1B', 'E_1C'])))
        send = smtp.return_value.__enter__.return_value.send_message
        send.assert_called_once()
        message = send.call_args.args[0]
        self.assertEqual(message.get_content_type(), 'multipart/alternative')
        self.assertEqual(message['To'], 't@example.invalid')
        self.assertEqual(message['Reply-To'], REPLY_TO)
        parts = message.get_payload()
        self.assertEqual([p.get_content_type() for p in parts], ['text/plain', 'text/html'])
        for part in parts:
            self.assertIn('en papel'.encode(), part.get_payload(decode=True))
            self.assertIn('Jefatura de Estudios'.encode(), part.get_payload(decode=True))
            self.assertIn(REPLY_TO.encode(), part.get_payload(decode=True))
            self.assertIn(b'https://example.invalid/inbox', part.get_payload(decode=True))
