"""Pruebas con base temporal y entrega simulada."""
import os
import secrets
import tempfile
import unittest
from unittest.mock import patch

ADMIN = 'direccion@edumelilla.es'
TEACHER = 'docente@edumelilla.es'


class LoginTest(unittest.TestCase):
    def setUp(self):
        import settings
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.object(settings, 'BASE_DIR', tmp.name), patch.dict(os.environ, {
            'ADMIN_EMAILS': ADMIN, 'SECRET_KEY': secrets.token_hex(32),
            'SEND_ENABLED':'0', 'PUBLIC_BASE_URL':'https://localhost'
        }):
            import app
            settings.apply_app_config(app.app)
            self.app = app.app
            self.app.config['MANUAL_DOCUMENTS_ENABLED'] = False
            with self.app.app_context():
                app.init_db()
        self.app.testing = True
        self.client = self.app.test_client()
        for module in ('access', 'app'):
            self.enterContext(patch(module+'.get_allowed_user_map',return_value={TEACHER:{},ADMIN:{}}))
        self.mail = self.enterContext(patch('access.send_login_code_email',return_value=True))
        self.assertEqual(self.client.get('/admin/login').status_code,200)

    def post(self,path, email=ADMIN, token=''):
        with self.client.session_transaction() as s:
            csrf=s.get('csrf_token','')
        return self.client.post('/api/'+path, json=dict(email=email,token=token),
                                headers={'X-CSRF-Token':csrf}).status_code

    def issue(self):
        self.assertEqual(self.post('admin/request'),200)
        return self.mail.call_args.args[1]

    def test_admin(self):
        self.assertEqual(self.client.get('/api/dashboard').status_code,401)
        token=self.issue()
        self.assertEqual(len(token),8)
        self.assertEqual(self.post('verify_login',token=token),401)
        self.assertEqual(self.post('admin/login',token=token),200)
        self.assertEqual(self.client.get('/dashboard').status_code,200)
        self.assertEqual(self.post('upload'),403)
        self.assertEqual(self.post('actas/enviar'),403)
        self.assertEqual(self.post('admin/logout'),200)
        self.client.get('/admin/login')
        self.assertEqual(self.post('admin/login',token=token),401)

    def test_manual_documents_without_actas(self):
        from io import BytesIO
        from settings import ensure_storage_dirs
        self.app.config['MANUAL_DOCUMENTS_ENABLED'] = True
        ensure_storage_dirs(self.app)
        self.assertEqual(self.post('upload'), 401)
        self.assertEqual(self.post('admin/login', token=self.issue()), 200)
        self.assertEqual(self.post('actas/enviar'), 403)
        self.assertEqual(self.client.get('/dashboard').status_code, 200)
        self.assertEqual(self.client.post('/api/upload').status_code, 403)
        with self.client.session_transaction() as session:
            csrf = session['csrf_token']
        with patch('app.send_notification_email', return_value=True) as notify, \
                patch('app.pdf_text', return_value='Anexo'), \
                patch('app.get_allowed_user_map', return_value={TEACHER:dict(nombre='Docente',email=TEACHER)}):
            result = self.client.post('/api/upload', headers={'X-CSRF-Token':csrf},
                data={'file':(BytesIO(b'%PDF-test'),'Anexo.pdf'),
                      'users': '[{"email":"docente@edumelilla.es"}]'})
            self.assertEqual(result.status_code, 200)
            notify.assert_called_once_with(TEACHER, 'Docente', 'Anexo.pdf')

    def test_signer(self):
        self.post('admin/request',TEACHER)
        self.mail.assert_not_called()
        self.post('request_login',TEACHER)
        code=self.mail.call_args.args[1]
        self.assertEqual(self.post('verify_login',TEACHER,code),200)
        self.assertEqual(self.client.get('/dashboard').status_code,401)

    def test_limits(self):
        token=self.issue()
        self.post('admin/request')
        self.mail.assert_called_once()
        for _ in range(5):
            self.assertEqual(self.post('admin/login',token='x'),401)
        self.assertEqual(self.post('admin/login',token=token),401)

    def test_expiry(self):
        token=self.issue()
        import time
        with patch('access.time.time',return_value=time.time()+601):
            self.assertEqual(self.post('admin/login',token=token),401)

    def test_revocation(self):
        self.assertEqual(self.post('admin/login',token=self.issue()),200)
        self.app.config['ADMIN_EMAILS']=set()
        self.assertEqual(self.client.get('/dashboard').status_code,401)
