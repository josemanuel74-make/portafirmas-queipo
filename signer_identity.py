"""Vínculos privados entre cuenta activa y titular de un certificado personal."""
import hashlib
import hmac
import json
from pathlib import Path
import re
import unicodedata

from cryptography import x509

STORE = Path.home() / '.config' / 'portafirmas'


class IdentityError(Exception):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def document_id(value):
    value = str(value).strip().upper()
    if not re.fullmatch(r'(?:IDCES-)?[0-9XYZ][0-9]{7}[A-Z]', value, flags=re.ASCII):
        raise IdentityError('holder_missing')
    doc = value[-9:]
    number = int(doc[:-1].translate(str.maketrans('XYZ', '012')))
    if 'TRWAGMYFPDXBNJZSQVHLCKE'[number % 23] != doc[-1]:
        raise IdentityError('holder_missing')
    return doc


def tag(key, *parts):
    message = json.dumps(['portafirmas-identity-v1', *parts], ensure_ascii=False).encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def account_tag(key, account):
    return tag(key, 'account', account['email'].strip().lower(),
               unicodedata.normalize('NFC', account['nombre'].strip()))


def binding(key, account, value):
    handle = account_tag(key, account)
    return handle, tag(key, 'subject', handle, document_id(value))


def configured_account(account):
    if not account or not account.get('active'):
        raise IdentityError('unregistered')
    try:
        key = (STORE / 'identity.key').read_bytes()
        if len(key) != 32:
            raise ValueError()
        handle = account_tag(key, account)
        records = json.loads((STORE / 'identity.json').read_text(encoding='ascii'))
        if handle not in records:
            # Una autorización local, vinculada a la ficha exacta. La identidad
            # ordinaria tiene siempre prioridad, incluso si falla su validación.
            permission = STORE / 'pending-holder.tag'
            if records and permission.is_file() and hmac.compare_digest(
                    permission.read_bytes().strip(), handle.encode('ascii')):
                return key, handle, None
            raise IdentityError('unregistered')
        expected = records[handle]
        if not re.fullmatch('[a-f0-9]{64}', expected):
            raise ValueError()
        return key, handle, expected
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise IdentityError('identity_unavailable') from None


def _words(text):
    folded = unicodedata.normalize('NFD', text.casefold())
    return re.findall(r'[^\W\d_]+', ''.join(c for c in folded if not unicodedata.combining(c)))


def _check_pending_holder(leaf, account, key, identifier):
    surname, comma, given = account['nombre'].partition(',')
    if not comma:
        raise IdentityError('unregistered')
    for oid, expected in ((x509.NameOID.GIVEN_NAME, given), (x509.NameOID.SURNAME, surname)):
        values = leaf.subject.get_attributes_for_oid(oid)
        if len(values) != 1 or not _words(expected):
            raise IdentityError('holder_missing')
        actual = _words(values[0].value)
        if actual[:len(_words(expected))] != _words(expected):
            raise IdentityError('different_holder')
    # Tampoco admitir un certificado ya vinculado a otra cuenta del centro.
    records = json.loads((STORE / 'identity.json').read_text(encoding='ascii'))
    for handle, proof in records.items():
        if hmac.compare_digest(proof, tag(key, 'subject', handle, identifier)):
            raise IdentityError('different_holder')


def require_holder(leaf, account):
    key, handle, expected = configured_account(account)
    values = leaf.subject.get_attributes_for_oid(x509.NameOID.SERIAL_NUMBER)
    if len(values) != 1:
        raise IdentityError('holder_missing')
    identifier = document_id(values[0].value)
    if expected is None:
        _check_pending_holder(leaf, account, key, identifier)
        return 'pending_name'
    actual = tag(key, 'subject', handle, identifier)
    if not hmac.compare_digest(expected, actual):
        raise IdentityError('different_holder')
    return 'document_id'
