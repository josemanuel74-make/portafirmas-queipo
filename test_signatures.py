import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch, Mock
import signature_validation as v
import test_access


class ValidationTest(TestCase):
    def test_expired_and_future(self):
        now=datetime.now(timezone.utc)
        for days, reason in ((-3,'expired'), (1,'future')):
            leaf=Mock(not_valid_before_utc=now+timedelta(days=days),
                      not_valid_after_utc=now+timedelta(days=days+1))
            with self.assertRaises(v.Rejected) as rejected:
                v.check_dates(leaf)
            self.assertEqual(rejected.exception.reason,reason)

    def test_revocation_status(self):
        now=datetime.now(timezone.utc)
        leaf=Mock(serial_number=17)
        issuer=v.authority('AC_FNMT_Usuarios')
        for scenario, reason in [('expired','unavailable'),('revoked','revoked'),('offline','unavailable')]:
            crl=Mock(issuer=issuer.subject,last_update_utc=now-timedelta(days=2),
                     next_update_utc=now+timedelta(days=-1 if scenario=='expired' else 1))
            with patch.object(v,'public_path',return_value='/test/CRL.crl'), patch.object(v,'fetch_crl',
                    side_effect=TimeoutError if scenario=='offline' else None,return_value=crl), patch.dict(v._cache,clear=True):
                with self.assertRaises(v.Rejected) as error:
                    v.current_crl(leaf,issuer)
                self.assertEqual(error.exception.reason,reason)

    def test_authorities(self):
        for name,root in v.ISSUERS:
            ca=v.authority(name)
            ca.verify_directly_issued_by(v.authority(root))
            self.assertTrue(v.public_path(ca).endswith('.crl'))

    def test_invalid_pdf(self):
        with self.assertRaises(v.Rejected):
            v.validate_submission(b'%PDF',b'%PDF',0,account=None)


class EndpointTest(TestCase):
    setUp = test_access.LoginTest.setUp

    def test_persistence(self):
        import app
        email=test_access.TEACHER
        with self.client.session_transaction() as s:
            s['user_email']=email
            csrf=s['csrf_token']
        headers={'X-CSRF-Token':csrf}
        with self.app.app_context(),app.get_db() as db:
            db.execute("INSERT INTO documents (id,filename,total_signatures) VALUES ('doc','a.pdf',1)")
            db.execute("INSERT INTO signatures (id,document_id,user_name,user_email) VALUES ('sig','doc','Docente',?)",(email,))
        for key in ('UPLOAD_FOLDER','SIGNED_FOLDER'):
            Path(self.app.config[key]).mkdir(exist_ok=True)
        (Path(self.app.config['UPLOAD_FOLDER'])/'doc_a.pdf').write_bytes(b'%PDF')
        def submit():
            return self.client.post('/api/save_signed/sig',headers=headers,
                                    json={'base_revision':0,'signed_b64':base64.b64encode(b'%PDF').decode()})
        self.assertEqual(self.client.post('/api/sign/sig',headers=headers).status_code,410)
        for reason in ('different_holder','unregistered','holder_missing','identity_unavailable','expired','future','revoked','issuer','trust','usage','document','signature','unavailable'):
            with patch.object(app,'validate_submission',side_effect=v.Rejected(reason)):
                response=submit()
                self.assertEqual(response.status_code,503 if reason in ('unavailable','identity_unavailable') else 422)
                self.assertIn('pendiente',response.json['error'])
            with self.app.app_context(),app.get_db() as db:
                self.assertEqual(db.execute('SELECT status FROM signatures').fetchone()[0],'PENDING')
                self.assertEqual(db.execute('SELECT current_revision FROM documents').fetchone()[0],0)
            self.assertEqual(list(Path(self.app.config['SIGNED_FOLDER']).iterdir()),[])
        with patch.object(app,'validate_submission',return_value=None):
            self.assertEqual(submit().status_code,200)
            self.assertEqual(submit().status_code,409)
        self.mail.assert_not_called()
