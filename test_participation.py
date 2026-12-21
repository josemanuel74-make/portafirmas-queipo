import time
from unittest import TestCase

import test_access
from participation import participation


class ParticipationTest(TestCase):
    setUp = test_access.LoginTest.setUp

    def test_summary(self):
        import app
        with self.app.app_context(), app.get_db() as db:
            for doc in ('a', 'b', 'prueba-privada'):
                db.execute("INSERT INTO documents(id,filename,upload_date) VALUES (?, 'secret.pdf','2026-12-21 07:30:00')", (doc,))
                db.execute('INSERT INTO actas_sent VALUES (?,?,?,?)',(doc,doc,'lote',doc))
            for doc, name, status in [
                ('a','Pérez <L>','PENDING'),('a','Código','PENDING'),('a','Error','PENDING'),
                ('a','Final','SIGNED'),('a','Parcial','SIGNED'),('b','Parcial','PENDING'),
                ('a','Dirección','FENICIA'),('prueba-privada','Privado','PENDING')]:
                db.execute('INSERT INTO signatures(id,document_id,user_name,user_email,status) VALUES (?,?,?,?,?)',
                           (doc+name,doc,name,name,status))
            for actor,action,status,hour in [
                ('Pérez <L>','verify_login_code','SUCCESS','08:07'),
                ('Código','verify_login_code','SUCCESS','07:20'),
                ('Código','request_login_code','SUCCESS','08:09'),
                ('Error','signature_rejected','FAILURE','09:00'),
                ('Final','signature_rejected','FAILURE','09:00')]:
                db.execute("""INSERT INTO audit_logs(actor_type,actor_id,created_at,target_type,target_id,action,status)
                              VALUES ('signer',?,?,'signature',?,?,?)""",
                           (actor,'2026-12-21 '+hour+':00','a'+actor,action,status))
        with self.app.app_context():
            report = participation()
            self.assertEqual(report['total'],5)
            self.assertEqual(report['current']['total'],2)
            groups = report['groups']
            self.assertEqual([len(x) for x in groups.values()],[1]*5)
            self.assertEqual(groups['entered'][0]['access'],'21/12/2026 09:07')
            self.assertEqual(groups['absent'][0]['name'],'Código')
            self.assertEqual(groups['errors'][0]['errors'],1)
            self.assertEqual(groups['partial'][0]['pending'],['b'])
        with self.client.session_transaction() as s:
            s['user_email'] = test_access.TEACHER
        self.assertNotEqual(self.client.get('/dashboard').status_code,200)
        with self.client.session_transaction() as s:
            s.update(is_admin=True,admin_username=test_access.ADMIN,admin_since=time.time())
        html = self.client.get('/dashboard').get_data(as_text=True)
        self.assertIn('Pérez &lt;L&gt;', html)
        self.assertNotIn('secret.pdf',html)
        self.assertNotIn('Privado',html)
        self.mail.assert_not_called()
