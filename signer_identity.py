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
        expected = records.get(handle)
        if expected is None:
            raise IdentityError('unregistered')
        if not re.fullmatch('[a-f0-9]{64}', expected):
            raise ValueError()
        return key, handle, expected
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise IdentityError('identity_unavailable') from None


def require_holder(leaf, account):
    key, handle, expected = configured_account(account)
    values = leaf.subject.get_attributes_for_oid(x509.NameOID.SERIAL_NUMBER)
    if len(values) != 1:
        raise IdentityError('holder_missing')
    actual = tag(key, 'subject', handle, document_id(values[0].value))
    if not hmac.compare_digest(expected, actual):
        raise IdentityError('different_holder')
