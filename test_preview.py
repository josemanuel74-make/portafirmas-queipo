from unittest import TestCase
from pathlib import Path
import test_access


class PreviewTest(TestCase):
    setUp = test_access.LoginTest.setUp

    def test_preview_original_and_latest(self):
        import app
        html = self.client.get('/inbox').get_data(as_text=True)
        self.assertIn('class="view-pdf" target="_blank"', html)
        self.assertIn('download.href = doc.preview_url', html)
        self.assertNotIn('pdf-viewer', html)
        with self.app.app_context(), app.get_db() as db:
            db.execute("INSERT INTO documents (id,filename) VALUES ('doc','acta.pdf')")
            db.execute("INSERT INTO signatures (id,document_id,user_name,user_email) VALUES ('sig','doc','Docente',?)", (test_access.TEACHER,))
        for key, name, content in [('UPLOAD_FOLDER','doc_acta.pdf',b'%PDF-original'),
                                   ('SIGNED_FOLDER','doc_rev_1_SIGNED_acta.pdf',b'%PDF-signed')]:
            folder = Path(self.app.config[key])
            folder.mkdir(exist_ok=True)
            (folder/name).write_bytes(content)
            if key == 'SIGNED_FOLDER':
                with self.app.app_context(), app.get_db() as db:
                    db.execute("UPDATE documents SET current_signed_filename=?,current_revision=1", (name,))
            with self.client.session_transaction() as s:
                s['user_email'] = test_access.TEACHER
            url = self.client.get('/api/pending/'+test_access.TEACHER).json[0]['preview_url']
            with self.client.get(url) as pdf:
                self.assertEqual(pdf.data, content)
                self.assertEqual(pdf.mimetype, 'application/pdf')
                self.assertEqual(pdf.headers['X-Frame-Options'], 'DENY')
            with self.client.session_transaction() as s:
                s['user_email'] = test_access.ADMIN
            self.assertEqual(self.client.get(url).status_code,401)
        self.mail.assert_not_called()
