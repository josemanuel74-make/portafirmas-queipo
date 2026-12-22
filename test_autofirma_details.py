import json
from unittest import TestCase
import test_access
from incidents import client_details


class DiagnosticTest(TestCase):
    setUp = test_access.LoginTest.setUp

    def test_sanitized_report(self):
        import app
        with self.app.app_context(),app.get_db() as db:
            db.execute("INSERT INTO documents (id,filename) VALUES ('doc','doc.pdf')")
            db.execute("INSERT INTO signatures (id,document_id,user_name,user_email) VALUES ('sig','doc','Docente',?)",(test_access.TEACHER,))
        with self.client.session_transaction() as s:
            s['user_email'] = test_access.TEACHER
            csrf = s['csrf_token']

        def send(code):
            response = self.client.post('/api/autofirma_error/sig', headers={'X-CSRF-Token':csrf},
                json=dict(reason='autofirma',code=code,exception='java.lang.Exception',
                          phase='callback',mode='bulk',message='/Users/private/secret.pdf'))
            return response.status_code

        self.assertEqual(send('SAF_09'),204)
        self.assertEqual(send('SAF_09'),204)
        self.assertEqual(send('SAF_19'),204)
        self.assertEqual(send('SAF_19 secret'),400)
        with self.app.app_context(),app.get_db() as db:
            rows = db.execute("SELECT details_json FROM audit_logs WHERE action='autofirma_error' ORDER BY id").fetchall()
            self.assertEqual(len(rows),2)
            self.assertNotIn('secret',str([row[0] for row in rows]))
            self.assertEqual(json.loads(rows[0][0])['code'],'SAF_09')
            item = app.incidents()['PENDING'][0]['items'][0]
            self.assertIn('SAF_19',item['summary'])
            self.assertIn('Lote',item['summary'])
            self.assertIn('certificados',item['message'])
        self.mail.assert_not_called()

    def test_rejects_free_text(self):
        for key in ('reason','exception','mode','code','phase'):
            for value in ('private@example.invalid',{},42):
                self.assertIsNone(client_details({'reason':'autofirma',key:value}))

    def test_compatible(self):
        from incidents import client_summary
        for reason in ('af_unknown','af_store','af_memory','af_response'):
            info = client_details(dict(reason=reason,mode='compatible',phase='callback',message='secret'))
            self.assertIn('Individual compatible',client_summary(info))
            self.assertNotIn('secret',str(info))

    def test_selection_phases(self):
        from incidents import client_summary
        for phase in ('select', 'after_select'):
            info = client_details(dict(reason='af_interrupted', phase=phase, certificate='secret'))
            self.assertIn('certificado',client_summary(info))
            self.assertNotIn('secret',str(info))
        self.assertIsNone(client_details(dict(reason='autofirma',phase='secret')))
