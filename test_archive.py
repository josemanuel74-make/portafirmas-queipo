"""Descargas de actas con archivos sintéticos y una base temporal."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from flask import Flask
import actas
from db import get_db, init_db


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        app = Flask(__name__)
        app.config.update(SECRET_KEY='test', ADMIN_EMAILS=['owner', 'admin'],
                          DATABASE=str(self.root / 'db'), SIGNED_FOLDER=temp.name)
        app.register_blueprint(actas.actas)
        ctx = app.app_context()
        ctx.push()
        self.addCleanup(ctx.pop)
        init_db()
        self.client = app.test_client()
        for name, value in [('load_users', []), ('director_email', 'owner'),
                            ('pdf_text', 'Curso académico: 2026/2027. Acta de 1ª evaluación')]:
            mock = patch.object(actas, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        self.url = '/api/actas/terminadas'
        self.payload = b'%PDF-1.6\nfirmado\n%%EOF'
        with get_db() as db:
            for doc in ['uno', 'dos', 'prueba-privada', 'pendiente']:
                file = doc + '_rev_1_SIGNED_doc.pdf'
                (self.root / file).write_bytes(self.payload)
                db.execute("INSERT INTO documents(id,filename,current_revision,total_signatures,current_signed_filename) VALUES (?,?,1,1,?)",
                           (doc, 'B_1C_Ciencias.pdf', file))
                db.execute("INSERT INTO actas_sent VALUES(?,?,?,?)", (doc, doc, doc, 'B_1C'))
                db.execute("INSERT INTO signatures(id,document_id,status,user_name,user_email) VALUES(?,?,?,'a','b')",
                           (doc, doc, 'PENDING' if doc == 'pendiente' else 'SIGNED'))

    def login(self, who):
        with self.client.session_transaction() as s:
            s.update(is_admin=True, admin_username=who, admin_since=time.time())

    def test_access(self):
        self.assertEqual(self.client.get(self.url+'/oficiales.zip').status_code, 401)
        self.login('admin')
        self.assertEqual(self.client.get(self.url).json, {'oficiales': 2})
        self.assertEqual(self.client.get(self.url+'/pruebas.zip').status_code, 404)

    def test_archives(self):
        self.login('owner')
        for kind, count in [('pruebas', 1), ('oficiales', 2)]:
            response = self.client.get(self.url+'/'+kind+'.zip')
            with ZipFile(BytesIO(response.data)) as z:
                self.assertEqual(len(set(z.namelist())), count)
                for name in z.namelist():
                    self.assertIn('B_1C_Ciencias_1a_evaluacion_2026-2027', name)
                    self.assertEqual(name.startswith('PRUEBA_'), kind == 'pruebas')
                    self.assertEqual(z.read(name), self.payload)
            response.close()

    def test_no_partial_archive(self):
        self.login('admin')
        (self.root / 'uno_rev_1_SIGNED_doc.pdf').unlink()
        self.assertEqual(self.client.get(self.url+'/oficiales.zip').status_code, 409)

    def external(self):
        with get_db() as db:
            db.execute("""INSERT INTO audit_logs(actor_type,actor_id,action,target_type,target_id,details_json)
                VALUES ('system','owner','direccion_fenicia','lote','scheduled-key','{"total":2}')""")
            for doc in ('uno','dos'):
                db.execute("UPDATE actas_sent SET batch='scheduled-key' WHERE doc_id=?", (doc,))
                db.execute("UPDATE documents SET total_signatures=2 WHERE id=?", (doc,))
                db.execute("""INSERT INTO signatures(id,document_id,status,user_name,user_email)
                    VALUES(?,?,'FENICIA','Dirección','owner')""", ('ext-'+doc,doc))
        self.login('owner')
        self.url2 = '/api/actas/fenicia'
        self.zip = self.url + '/fenicia.zip'
        self.enterContext(patch.object(actas,'load_users',return_value=[dict(email='owner')]))

    def test_external_access(self):
        self.external()
        self.assertEqual(self.client.get(self.url).json['oficiales'],0)
        self.assertEqual(self.client.get(self.url2).json['available'],2)
        with self.client.get(self.zip) as result:
            with ZipFile(BytesIO(result.data)) as z:
                self.assertEqual(len(z.namelist()),2)
                self.assertEqual(z.read(z.namelist()[0]),self.payload)
        self.login('admin')
        self.assertEqual(self.client.get(self.zip).status_code,404)
        self.assertEqual(self.client.post(self.url2).status_code,403)
        self.login('owner')
        with get_db() as db:
            db.execute("UPDATE signatures SET status='PENDING' WHERE id='dos'")
        self.assertEqual(self.client.get(self.zip).status_code,404)
        self.assertEqual(self.client.get(self.url2).json['ready'],1)
        self.assertEqual(self.client.post(self.url2).status_code,409)

    def test_external_import(self):
        import signature_validation as val
        self.external()
        (self.root/'dos_rev_1_SIGNED_doc.pdf').write_bytes(self.payload+b'dos')
        def upload(data):
            return self.client.post(self.url2,data={'pdf':(BytesIO(data),'renombrado.pdf')})
        final=self.payload+b'otra firma'
        with patch.object(val,'validate_submission',side_effect=val.Rejected('different_holder')):
            self.assertEqual(upload(final).status_code,422)
        self.assertEqual(upload(b'%PDF-distinto').status_code,409)
        with patch.object(val,'validate_submission',return_value='document_id'):
            self.assertEqual(upload(final).status_code,200)
            self.assertEqual(upload(final).status_code,409)
        self.assertEqual(self.client.get(self.url2).json,dict(available=1,ready=2,done=1,total=2))
        with self.client.get(self.url+'/oficiales.zip') as result:
            with ZipFile(BytesIO(result.data)) as z:
                self.assertEqual(z.read(z.namelist()[0]),final)
