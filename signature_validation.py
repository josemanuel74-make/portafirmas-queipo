"""Verificación local de firmas PAdES del personal. Solo se descargan CRL públicas."""
from datetime import datetime, timezone
from functools import lru_cache
from http.client import HTTPConnection, IncompleteRead
from io import BytesIO
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import urlsplit

from signer_identity import IdentityError, require_holder
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from asn1crypto.x509 import Certificate
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko.sign.validation.status import SignatureCoverageLevel
from pyhanko_certvalidator import ValidationContext


class Rejected(Exception):
    messages = {
        'different_holder': 'El certificado pertenece a otra persona. Selecciona tu propio certificado o inicia sesión con la cuenta correcta.',
        'unregistered': 'Dirección debe verificar tu cuenta antes de que puedas firmar. Contacta con Dirección.',
        'holder_missing': 'No podemos identificar al titular. Elige un certificado personal de la FNMT con DNI o NIE válido.',
        'identity_unavailable': 'Ahora no podemos comprobar tu identidad. Inténtalo más tarde o avisa a Dirección.',
        'expired': 'El certificado ha caducado. Renuévalo o selecciona otro vigente.',
        'future': 'El certificado todavía no está vigente. Comprueba su fecha de inicio o elige otro.',
        'revoked': 'El certificado está revocado. Selecciona otro vigente o solicita uno nuevo a la FNMT.',
        'issuer': 'Usa un certificado personal de la FNMT de Ciudadano o Sector Público. Si lo necesitas, consulta con Dirección.',
        'usage': 'El certificado elegido no permite esta firma. Selecciona un certificado personal de firma.',
        'unavailable': 'No podemos comprobar ahora el estado del certificado con la FNMT. Inténtalo más tarde. Si persiste, avisa a Dirección.',
        'trust': 'No se ha podido validar la cadena del certificado. Compruébalo con la FNMT o consulta con Dirección.',
        'signature': 'No se ha podido validar la firma del PDF. Abre de nuevo el documento y repite la firma con AutoFirma.',
        'document': 'El documento recibido no coincide con la versión pendiente. Recarga la bandeja y firma la versión actual.',
    }

    def __init__(self, reason):
        self.reason = reason
        super().__init__(self.messages[reason] + ' El documento sigue pendiente.')


BASE = Path(__file__).with_name('fnmt')
ISSUERS = (
    ('AC_FNMT_Usuarios', 'AC_Raiz_FNMT-RCM_SHA256'),
    ('AC_Sector_Publico', 'AC_Raiz_FNMT-RCM_SHA256'),
    ('AC_Sector_Publico_G2', 'AC_Raiz_FNMT-RCM_G2'),
    ('AC_Usuarios_G2', 'AC_Raiz_FNMT-RCM_G2'),
)
_cache = {}
_lock = threading.Lock()


@lru_cache(maxsize=6)
def authority(name):
    return x509.load_pem_x509_certificate((BASE / (name + '.pem')).read_bytes())


def issuer_for(leaf):
    for ca, root in ISSUERS:
        issuer = authority(ca)
        if leaf.issuer == issuer.subject:
            try:
                leaf.verify_directly_issued_by(issuer)
            except Exception:
                raise Rejected('trust') from None
            return issuer, authority(root)
    raise Rejected('issuer')


def public_path(cert):
    points = cert.extensions.get_extension_for_class(x509.CRLDistributionPoints).value
    for point in points:
        for location in point.full_name or ():
            if not isinstance(location, x509.UniformResourceIdentifier):
                continue
            url = urlsplit(location.value)
            if (url.scheme in ('http', 'https') and url.netloc == 'www.cert.fnmt.es'
                    and re.fullmatch(r'/[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+[.]crl', url.path, re.I)):
                return url.path
    raise Rejected('unavailable')


def _download_crl(path, timeout):
    # Servidor fijo, sin redirecciones ni parámetros procedentes del navegador.
    conn = HTTPConnection('www.cert.fnmt.es', timeout=timeout)
    try:
        conn.request('GET', path)
        response = conn.getresponse()
        if response.status in (408, 429, 500, 502, 503, 504) and not response.getheader('Retry-After'):
            raise ConnectionError('Servicio FNMT temporalmente no disponible')
        if response.status != 200:
            raise Rejected('unavailable')
        limit = 16 * 1024 * 1024
        data = response.read(limit + 1)
        if len(data) > limit:
            raise Rejected('unavailable')
        if not data or response.length:
            raise IncompleteRead(data)
        return x509.load_der_x509_crl(data)
    finally:
        conn.close()


def fetch_crl(path):
    # Repetir solo el GET público, nunca la firma ni el guardado del PDF.
    for delay, timeout in ((0, 6), (0.5, 3), (1, 2)):
        if delay:
            time.sleep(delay)
        try:
            return _download_crl(path, timeout)
        except (OSError, IncompleteRead):
            continue
    raise Rejected('unavailable')


def current_crl(cert, issuer):
    try:
        path = public_path(cert)
        key = (issuer.serial_number, path)
        with _lock:
            cached, deadline = _cache.get(key, (None, 0))
        now = datetime.now(timezone.utc)
        if not (cached and deadline > time.monotonic() and
                cached.last_update_utc <= now < cached.next_update_utc):
            cached = fetch_crl(path)
            now = datetime.now(timezone.utc)
            if (cached.issuer != issuer.subject or not cached.is_signature_valid(issuer.public_key())
                    or not cached.next_update_utc or not cached.last_update_utc <= now < cached.next_update_utc):
                raise Rejected('unavailable')
            with _lock:
                _cache[key] = (cached, time.monotonic() + 900)
        if cached.get_revoked_certificate_by_serial_number(cert.serial_number) is not None:
            raise Rejected('trust' if cert in [authority(c) for c,_ in ISSUERS] else 'revoked')
        return cached.public_bytes(Encoding.DER)
    except Rejected:
        raise
    except Exception:
        raise Rejected('unavailable') from None


def check_dates(leaf):
    now = datetime.now(timezone.utc)
    if now < leaf.not_valid_before_utc:
        raise Rejected('future')
    if now > leaf.not_valid_after_utc:
        raise Rejected('expired')


def verify_certificate(sig):
    leaf = x509.load_der_x509_certificate(sig.signer_cert.dump())
    issuer, root = issuer_for(leaf)
    check_dates(leaf)
    if not all(leaf.subject.get_attributes_for_oid(oid) for oid in
               (x509.NameOID.GIVEN_NAME, x509.NameOID.SURNAME)):
        raise Rejected('usage')
    crls = [current_crl(issuer, root), current_crl(leaf, issuer)]
    def asn(cert):
        return Certificate.load(cert.public_bytes(Encoding.DER))
    ctx = ValidationContext(trust_roots=[asn(root)], other_certs=[asn(issuer)],
                            allow_fetching=False, crls=crls, revocation_mode='require')
    status = validate_pdf_signature(sig, signer_validation_context=ctx)
    if not status.intact or not status.valid or status.coverage != SignatureCoverageLevel.ENTIRE_FILE:
        raise Rejected('signature')
    if status.revoked:
        raise Rejected('revoked')
    if not status.trusted or not status.bottom_line:
        raise Rejected('trust')
    return leaf


def appearance(data):
    # AutoFirma puede reescribir el primer PDF. Compara páginas sin la anotación de firma.
    result = subprocess.run([shutil.which('pdftoppm') or '/opt/homebrew/bin/pdftoppm',
                             '-hide-annotations', '-scale-to', '842', '-gray', '-'],
                            input=data, capture_output=True, timeout=30, check=True)
    if not result.stdout:
        raise Rejected('document')
    return result.stdout


def validate_submission(previous, signed, revision, *, account):
    try:
        old = PdfFileReader(BytesIO(previous))
        new = PdfFileReader(BytesIO(signed))
        before, after = old.embedded_signatures, new.embedded_signatures
        if len(after) != len(before) + 1 or len(before) < revision:
            raise Rejected('signature')
        if before and (not signed.startswith(previous) or
                       [s.pkcs7_content for s in before] != [s.pkcs7_content for s in after[:-1]]):
            raise Rejected('document')
        leaf = verify_certificate(after[-1])
        method = require_holder(leaf, account)
        if appearance(previous) != appearance(signed):
            raise Rejected('document')
        return method
    except IdentityError as exc:
        raise Rejected(exc.reason) from None
    except Rejected:
        raise
    except Exception:
        raise Rejected('signature') from None
