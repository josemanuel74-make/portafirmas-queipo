from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
import base64
import test_access


class RecoveryTest(TestCase):
    def setUp(self):
        test_access.LoginTest.setUp(self)
        import app
        with self.app.app_context(), app.get_db() as db:
            db.execute("INSERT INTO documents(id,filename,total_signatures) VALUES ('doc','a.pdf',2)")
            db.execute("INSERT INTO signatures(id,document_id,user_name,user_email) VALUES ('sig','doc','Docente',?)",(test_access.TEACHER,))
        with self.client.session_transaction() as s:
            s['user_email'] = test_access.TEACHER
            self.headers = {'X-CSRF-Token':s['csrf_token']}

    def test_state_only_own(self):
        import app
        url = '/api/signature_state/sig'
        self.assertEqual(self.client.get(url).json, {'state':'PENDING','revision':0})
        with self.app.app_context(), app.get_db() as db:
            db.execute("UPDATE signatures SET status='SIGNED'")
            db.execute("UPDATE documents SET current_revision=1,current_signed_filename='doc_rev_1_SIGNED_a.pdf'")
        result = self.client.get(url)
        self.assertEqual(result.json['state'],'SIGNED')
        self.assertEqual(result.json['signed_url'],'/signed/doc_rev_1_SIGNED_a.pdf')
        self.assertIn('no-store',result.headers['Cache-Control'])
        with self.client.session_transaction() as s:
            s['user_email'] = test_access.ADMIN
        self.assertEqual(self.client.get(url).status_code,401)
        self.mail.assert_not_called()

    def test_missing(self):
        import app
        with patch.object(app,'configured_account'):
            self.assertEqual(self.client.get('/api/prepare_signature/sig').status_code,409)
        with self.app.app_context(), app.get_db() as db:
            self.assertIn('file_missing',db.execute("SELECT details_json FROM audit_logs").fetchone()[0])
            self.assertEqual(db.execute("SELECT status FROM signatures").fetchone()[0],'PENDING')

    def test_race(self):
        import app
        def competing_signature(*a,**kw):
            with app.get_db() as db:
                db.execute("UPDATE documents SET current_revision=1")
        folder = Path(self.app.config['UPLOAD_FOLDER'])
        folder.mkdir(exist_ok=True)
        (folder/'doc_a.pdf').write_bytes(b'%PDF')
        with patch.object(app,'validate_submission',side_effect=competing_signature):
            result = self.client.post('/api/save_signed/sig',headers=self.headers,
                     json={'base_revision':0,'signed_b64':base64.b64encode(b'%PDF').decode()})
        self.assertEqual(result.status_code,409)
        with self.app.app_context(), app.get_db() as db:
            self.assertIn('stale_revision',db.execute("SELECT details_json FROM audit_logs").fetchone()[0])
            self.assertEqual(db.execute("SELECT status FROM signatures").fetchone()[0],'PENDING')
        self.mail.assert_not_called()
