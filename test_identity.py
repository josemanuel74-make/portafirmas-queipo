import base64
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography import x509
from enroll_identities import build
import signer_identity as identity
import test_access


def person(name='Prueba, Docente', email=test_access.TEACHER):
    return {'nombre': name, 'email': email, 'active': True}


def holder(*ids):
    return SimpleNamespace(subject=x509.Name([
        x509.NameAttribute(x509.NameOID.SERIAL_NUMBER, v) for v in ids
    ]))


class IdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.store = Path(tmp)
        self.enterContext(patch.object(identity, 'STORE', self.store))
        self.key = secrets.token_bytes(32)
        (self.store / 'identity.key').write_bytes(self.key)
        records = dict([identity.binding(self.key, person(), '00000000T')])
        (self.store / 'identity.json').write_text(json.dumps(records))

    def test_exact_document_even_after_renewal(self):
        for value in ('IDCES-00000000T', '00000000T'):
            identity.require_holder(holder(value), person())
        self.assertEqual(identity.document_id('IDCES-X0000000T'), 'X0000000T')

    def test_other_holder_and_ambiguous_subject(self):
        for values, reason in [(('IDCES-00000001R',), 'different_holder'),
                               (('00000000R',), 'holder_missing'),
                               (('00000000T','00000001R'), 'holder_missing'),
                               ((), 'holder_missing')]:
            with self.assertRaises(identity.IdentityError) as err:
                identity.require_holder(holder(*values), person())
            self.assertEqual(err.exception.reason, reason)

    def test_other_account_same_name_and_inactive(self):
        for user in (person(email=test_access.ADMIN),person('Prueba, Otra'),None,dict(person(),active=False)):
            with self.assertRaises(identity.IdentityError):
                identity.require_holder(holder('IDCES-00000000T'), user)

    def test_fail_closed_missing_key(self):
        (self.store / 'identity.key').unlink()
        with self.assertRaises(identity.IdentityError) as err:
            identity.require_holder(holder('IDCES-00000000T'),person())
        self.assertEqual(err.exception.reason,'identity_unavailable')

    def test_import_rejects_conflicts(self):
        user=person()
        row=(user['nombre'],'00000000T',user['email'])
        self.assertEqual(len(build([user],[row,row],{},self.key)[0]),1)
        self.assertFalse(build([user],[row,(user['nombre'],'00000001R',user['email'])],{},self.key)[0])
        self.assertFalse(build([user,person(email=test_access.ADMIN)],[row],{},self.key)[0])


class SessionTest(unittest.TestCase):
    setUp = test_access.LoginTest.setUp

    def test_client_cannot_specify_identity(self):
        import app
        teacher = person()
        with self.client.session_transaction() as s:
            s['user_email'] = teacher['email']
            csrf = s['csrf_token']
        with self.app.app_context(),app.get_db() as db:
            db.execute("INSERT INTO documents (id,filename,total_signatures) VALUES ('doc','a.pdf',1)")
            db.execute("INSERT INTO signatures (id,document_id,user_name,user_email) VALUES ('sig','doc','Nombre',?)",
                       (teacher['email'],))
        location = Path(self.app.config['UPLOAD_FOLDER'])
        location.mkdir(exist_ok=True)
        (location/'doc_a.pdf').write_bytes(b'%PDF')
        with patch.object(app,'get_allowed_user_map',return_value={teacher['email']: teacher}), \
             patch.object(app,'validate_submission',side_effect=app.Rejected('different_holder')) as validate:
            response = self.client.post('/api/save_signed/sig',headers={'X-CSRF-Token':csrf},json={
                'email':test_access.ADMIN, 'account':person(email=test_access.ADMIN),
                'signed_b64':base64.b64encode(b'%PDF').decode(),'base_revision':0})
            self.assertEqual(validate.call_args.kwargs['account'],teacher)
            self.assertEqual(response.status_code,422)
            self.assertIn('otra persona',response.json['error'])
            with self.app.app_context(),app.get_db() as db:
                self.assertEqual(db.execute('SELECT status FROM signatures').fetchone()[0],'PENDING')
                self.assertEqual(json.loads(db.execute('SELECT details_json FROM audit_logs').fetchone()[0])['reason'],
                                 'different_holder')
        self.mail.assert_not_called()


class PendingIdentityTests(unittest.TestCase):

    def setUp(self):
        IdentityTests.setUp(self)
        self.account = person('Pérez, Ejemplo', 'ejemplo@example.org')
        handle = identity.account_tag(self.key, self.account)
        (self.store / 'pending-holder.tag').write_text(handle, encoding='ascii')

    def certificate(self, given='EJEMPLO', surname='PEREZ SEGUNDO', serial='IDCES-00000001R'):
        return SimpleNamespace(subject=x509.Name([
            x509.NameAttribute(x509.NameOID.SERIAL_NUMBER, serial),
            x509.NameAttribute(x509.NameOID.GIVEN_NAME, given),
            x509.NameAttribute(x509.NameOID.SURNAME, surname),
        ]))

    def test_only_named_account(self):
        self.assertEqual(identity.require_holder(self.certificate(), self.account), 'pending_name')
        for change in (dict(active=False), dict(email='otra@example.org'), dict(nombre='Pérez, Otro')):
            with self.assertRaises(identity.IdentityError):
                identity.require_holder(self.certificate(), dict(self.account, **change))

    def test_wrong_name_wrong_identifier_or_other_account(self):
        for change in (dict(given='Ejemplos'), dict(surname='Otro'), dict(serial='IDCES-00000000T'),
                       dict(serial='00000001T')):
            with self.assertRaises(identity.IdentityError):
                identity.require_holder(self.certificate(**change), self.account)

    def test_normal_enrollment_takes_precedence(self):
        handle, proof = identity.binding(self.key, self.account, '00000002W')
        (self.store / 'identity.json').write_text(json.dumps({handle: proof}))
        with self.assertRaises(identity.IdentityError):
            identity.require_holder(self.certificate(), self.account)
        self.assertEqual(identity.require_holder(self.certificate(serial='00000002W'), self.account), 'document_id')
