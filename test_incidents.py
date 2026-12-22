import time
from datetime import datetime, timezone, timedelta
from unittest import TestCase
from unittest.mock import Mock, patch

import test_access
import signature_validation as v


class IncidentTest(TestCase):
    setUp = test_access.LoginTest.setUp

    def test_dashboard_and_ownership(self):
        import app
        with self.app.app_context(), app.get_db() as db:
            db.execute("INSERT INTO documents (id,filename) VALUES ('doc','private.pdf')")
            db.execute("INSERT INTO signatures (id,document_id,user_name,user_email,status) VALUES ('sig','doc','A <B>',?,'PENDING')", (test_access.TEACHER,))
        with self.client.session_transaction() as s:
            csrf = s['csrf_token']

        def send(reason):
            return self.client.post('/api/autofirma_error/sig', json={'reason': reason},
                                    headers={'X-CSRF-Token': csrf}).status_code

        self.assertEqual(send('rubric'), 401)
        with self.client.session_transaction() as s:
            s['user_email'] = test_access.ADMIN
        self.assertEqual(send('rubric'), 401)
        with self.client.session_transaction() as s:
            s['user_email'] = test_access.TEACHER
        self.assertEqual(send('free text'), 400)
        self.assertEqual(send('af_timeout'), 204)
        self.assertEqual(send('af_timeout'), 204)
        self.assertNotEqual(self.client.get('/dashboard').status_code, 200)
        with self.client.session_transaction() as s:
            s.update(is_admin=True, admin_username=test_access.ADMIN, admin_since=time.time())
        html = self.client.get('/dashboard').get_data(as_text=True)
        self.assertIn('A &lt;B&gt;', html)
        self.assertIn('no respondió a tiempo', html)
        with self.app.app_context(), app.get_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_logs WHERE action='autofirma_error'").fetchone()[0], 1)
            db.execute("UPDATE signatures SET status='SIGNED'")
        with self.app.app_context():
            status = app.incidents()
            self.assertFalse(status['PENDING'])
            self.assertEqual(len(status['SIGNED']), 1)
        self.assertEqual(send('rubric'), 409)
        self.mail.assert_not_called()


class RefreshTest(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(v._cache, clear=True))
        self.enterContext(patch.object(v, 'public_path', return_value='/crls/test.crl'))
        self.download = self.enterContext(patch.object(v, '_download_crl'))
        self.ca = v.authority('AC_FNMT_Usuarios')
        self.leaf = Mock(serial_number=1)

    def crl(self, days):
        now = datetime.now(timezone.utc)
        c = Mock(issuer=self.ca.subject, last_update_utc=now-timedelta(days=2),
                 next_update_utc=now+timedelta(days=days))
        c.get_revoked_certificate_by_serial_number.return_value = None
        c.public_bytes.return_value = b'fresh'
        return c

    def test_refresh(self):
        self.download.side_effect = [self.crl(-1), self.crl(1)]
        self.assertEqual(v.current_crl(self.leaf,self.ca), b'fresh')
        self.assertTrue(self.download.call_args.kwargs['refresh'])

    def test_expired_again(self):
        self.download.return_value = self.crl(-1)
        with self.assertRaises(v.Rejected) as err:
            v.current_crl(self.leaf,self.ca)
        self.assertEqual((err.exception.diagnostic, err.exception.stage), ('expired','personal'))
        self.assertFalse(v._cache)

    def test_revoked_after_refresh(self):
        c = self.crl(1)
        c.get_revoked_certificate_by_serial_number.return_value = Mock()
        self.download.side_effect = [v.Rejected('unavailable','format'), c]
        with self.assertRaises(v.Rejected) as err:
            v.current_crl(self.leaf,self.ca)
        self.assertEqual(err.exception.reason, 'revoked')


class IssuerTest(TestCase):
    def test_only_fixed_labels_and_no_new_trust(self):
        for text, expected in [('AC DNIE 006', 'issuer_dnie'), ('AC FNMT Otros','issuer_fnmt'),
                               ('ACCVCA-120','issuer_accv'),('Persona privada 12345', 'issuer_other')]:
            name = v.x509.Name([v.x509.NameAttribute(v.x509.NameOID.COMMON_NAME, text)])
            with self.assertRaises(v.Rejected) as rejected:
                v.issuer_for(Mock(issuer=name))
            self.assertEqual(rejected.exception.reason,'issuer')
            self.assertEqual(rejected.exception.diagnostic,expected)
            self.assertNotIn(text,str(rejected.exception))

    def test_official_issuers_unchanged(self):
        for name,root in v.ISSUERS:
            ca = v.authority(name)
            leaf = Mock(issuer=ca.subject)
            self.assertEqual(v.issuer_for(leaf),(ca,v.authority(root)))
            leaf.verify_directly_issued_by.assert_called_once_with(ca)
            leaf.verify_directly_issued_by.side_effect=ValueError()
            with self.assertRaises(v.Rejected) as rejected:
                v.issuer_for(leaf)
            self.assertEqual(rejected.exception.reason,'trust')
