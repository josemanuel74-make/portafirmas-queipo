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
from urllib.parse import unquote, urlsplit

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
        'issuer': 'Emisor no admitido. En el ordenador pulsa «Elegir certificado FNMT y firmar» y selecciona tu certificado personal de Ciudadano o Sector Público. Si no aparece, comunica a Dirección solo el nombre del emisor.',
        'usage': 'El certificado elegido no permite esta firma. Selecciona un certificado personal de firma.',
        'unavailable': 'No podemos comprobar ahora el estado del certificado con la FNMT. Inténtalo más tarde. Si persiste, avisa a Dirección.',
        'trust': 'No se ha podido validar la cadena del certificado. Compruébalo con la FNMT o consulta con Dirección.',
        'signature': 'No se ha podido validar la firma del PDF. Abre de nuevo el documento y repite la firma con AutoFirma.',
        'document': 'El documento recibido no coincide con la versión pendiente. Recarga la bandeja y firma la versión actual.',
    }

    def __init__(self, reason, diagnostic=None):
        self.diagnostic = diagnostic
        self.stage = None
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


# Etiquetas de diagnóstico, sin valor de confianza. Nunca registrar el DN recibido.
ISSUER_LABELS = {
    'issuer_dnie': 'DNIe',
    'issuer_fnmt': 'FNMT-RCM (fuera de los perfiles admitidos)',
    'issuer_accv': 'ACCV',
    'issuer_camerfirma': 'Camerfirma',
    'issuer_firmaprofesional': 'Firmaprofesional',
    'issuer_izenpe': 'Izenpe',
    'issuer_other': 'Sin identificar',
}


def issuer_hint(name):
    fields = [attr.value.casefold() for attr in name
              if attr.oid in (x509.NameOID.COMMON_NAME, x509.NameOID.ORGANIZATION_NAME)
              and isinstance(attr.value, str)]
    for brand, code in (('dnie', 'issuer_dnie'), ('fnmt', 'issuer_fnmt'),
                        ('accv', 'issuer_accv'), ('camerfirma', 'issuer_camerfirma'),
                        ('firmaprofesional', 'issuer_firmaprofesional'), ('izenpe', 'issuer_izenpe')):
        if any(brand in field for field in fields):
            return code
    return 'issuer_other'


def issuer_for(leaf):
    for ca, root in ISSUERS:
        issuer = authority(ca)
        if leaf.issuer == issuer.subject:
            try:
                leaf.verify_directly_issued_by(issuer)
            except Exception:
                raise Rejected('trust') from None
            return issuer, authority(root)
    raise Rejected('issuer', issuer_hint(leaf.issuer))


# Perfiles publicados por FNMT. Cada partición procede del certificado firmado.
# Nunca consultar un servidor LDAP ni utilizar la URL recibida como destino.
_PROFILES = {
    'AC_FNMT_Usuarios': ('crlsacusu', 'CRLU', 'ldapusu.cert.fnmt.es'),
    'AC_Sector_Publico': ('crlsacsp', 'CRL', 'ldapsp.cert.fnmt.es'),
    'AC_Usuarios_G2': ('crlacusuG2', 'CRL', None),
    'AC_Sector_Publico_G2': ('crlsacspG2', 'CRL', None),
}


def _partition_name(value, profile):
    """Solo se reutiliza el identificador de partición del emisor ya verificado."""
    folder, prefix, _ = profile
    if re.fullmatch(prefix + r'-?[0-9]{1,9}', value, re.I | re.ASCII):
        return f'/{folder}/{value.upper()}.crl'


def _partition_path(url, profile):
    _, _, ldap_host = profile
    if not ldap_host or url.scheme not in ('ldap', 'ldaps'):
        return None
    port = ':389' if url.scheme == 'ldap' else ':636'
    if url.netloc.lower() not in (ldap_host, ldap_host + port, ldap_host + '.', ldap_host + '.' + port):
        return None
    dn = unquote(url.path).lstrip('/')
    first = re.split('[,;]', dn, maxsplit=1)[0].strip()
    key, sep, value = first.partition('=')
    if sep and key.strip().lower() in ('cn', '2.5.4.3'):
        # FNMT Usuarios publica dos series LDAP distintas, CRL y CRLU.
        # Mantener el identificador íntegro, incluso los ceros iniciales.
        value = value.strip()
        if profile == _PROFILES['AC_FNMT_Usuarios'] and re.fullmatch(
                r'CRL[0-9]{1,9}', value, re.I | re.ASCII):
            return f'/{profile[0]}/{value.upper()}.crl'
        return _partition_name(value, profile)


def _directory_path(rdn, profile):
    # La hoja del nombre debe identificar una única lista, nunca la persona.
    if len(rdn) == 1:
        attr = next(iter(rdn))
        if attr.oid == x509.NameOID.COMMON_NAME:
            return _partition_name(attr.value, profile)


def public_path(cert):
    try:
        points = cert.extensions.get_extension_for_class(x509.CRLDistributionPoints).value
    except x509.ExtensionNotFound:
        raise Rejected('unavailable', 'path_missing') from None
    profile = next((p for name, p in _PROFILES.items() if cert.issuer == authority(name).subject), None)
    alternative = set()
    diagnosis = 'path_empty'
    for point in points:
        if isinstance(point.relative_name, x509.RelativeDistinguishedName):
            diagnosis = 'path_relative'
            if profile and not point.crl_issuer:
                path = _directory_path(point.relative_name, profile)
                if path:
                    alternative.add(path)
        for location in point.full_name or ():
            if isinstance(location, x509.DirectoryName):
                diagnosis = 'path_directory'
                if profile and location.value.rdns and not point.crl_issuer:
                    path = _directory_path(location.value.rdns[-1], profile)
                    if path:
                        alternative.add(path)
                continue
            if not isinstance(location, x509.UniformResourceIdentifier):
                diagnosis = 'path_name'
                continue
            raw = location.value.strip()
            # Algunos puntos vienen etiquetados o con la URI completa escapada.
            raw = re.sub(r'^uri:\s*', '', raw, flags=re.I | re.ASCII)
            if re.match(r'^(?:ldaps?|https?)%3a', raw, re.I | re.ASCII):
                raw = unquote(raw)
            try:
                url = urlsplit(raw)
            except ValueError:
                diagnosis = 'path_format'
                continue
            if url.scheme in ('ldap', 'ldaps') and profile:
                diagnosis = 'path_ldap'
                path = _partition_path(url, profile)
                if path:
                    alternative.add(path)
                continue
            if url.scheme not in ('http', 'https'):
                diagnosis = 'path_protocol' if url.scheme else 'path_no_scheme'
                continue
            host = 'www.cert.fnmt.es'
            port = ':443' if url.scheme == 'https' else ':80'
            if url.netloc.lower() not in (host, host + port, host + '.', host + '.' + port):
                diagnosis = 'path_host'
                continue
            path = unquote(url.path)
            if path.count('/') == url.path.count('/') and re.fullmatch(
                    r'/[a-z0-9_-]+/[a-z0-9_-]+[.]crl', path, re.I | re.ASCII):
                return path
            diagnosis = 'path_format'
    if len(alternative) == 1:
        return alternative.pop()
    raise Rejected('unavailable', 'path_conflict' if alternative else diagnosis)


def _download_crl(path, timeout, *, refresh=False):
    # Servidor fijo, sin redirecciones ni parámetros procedentes del navegador.
    conn = HTTPConnection('www.cert.fnmt.es', timeout=timeout)
    try:
        if refresh:
            conn.request('GET', path, headers={'Cache-Control': 'no-cache', 'Pragma': 'no-cache'})
        else:
            conn.request('GET', path)
        response = conn.getresponse()
        if response.status in (408, 429, 500, 502, 503, 504) and not response.getheader('Retry-After'):
            raise ConnectionError('Servicio FNMT temporalmente no disponible')
        if response.status != 200:
            raise Rejected('unavailable', f'http_{response.status}')
        limit = 16 * 1024 * 1024
        data = response.read(limit + 1)
        if len(data) > limit:
            raise Rejected('unavailable', 'size')
        if not data or response.length:
            raise IncompleteRead(data)
        try:
            return x509.load_der_x509_crl(data)
        except ValueError:
            raise Rejected('unavailable', 'format') from None
    finally:
        conn.close()


def fetch_crl(path):
    # Repetir solo el GET público, nunca la firma ni el guardado del PDF.
    for delay, timeout in ((0, 6), (0.5, 3), (1, 2)):
        if delay:
            time.sleep(delay)
        try:
            return _download_crl(path, timeout)
        except (OSError, IncompleteRead) as exc:
            last = 'timeout' if isinstance(exc, TimeoutError) else 'offline'
    raise Rejected('unavailable', last)


def current_crl(cert, issuer):
    stage = 'autoridad' if issuer in [authority(root) for _, root in ISSUERS] else 'personal'
    try:
        path = public_path(cert)
        key = (issuer.serial_number, path)
        with _lock:
            cached, deadline = _cache.get(key, (None, 0))
        now = datetime.now(timezone.utc)
        if not (cached and deadline > time.monotonic() and
                cached.last_update_utc <= now < cached.next_update_utc):
            # Una respuesta intermedia puede estar caducada. Solo admitir una
            # lista vigente y firmada por la autoridad correspondiente.
            for refresh in (False, True):
                try:
                    cached = _download_crl(path, 4, refresh=True) if refresh else fetch_crl(path)
                except Rejected as exc:
                    if not refresh and exc.diagnostic == 'format':
                        continue
                    raise
                now = datetime.now(timezone.utc)
                if cached.issuer != issuer.subject or not cached.is_signature_valid(issuer.public_key()):
                    raise Rejected('unavailable', 'incorrect')
                if cached.next_update_utc and cached.last_update_utc <= now < cached.next_update_utc:
                    break
            else:
                raise Rejected('unavailable', 'expired')
            with _lock:
                _cache[key] = (cached, time.monotonic() + 900)
        if cached.get_revoked_certificate_by_serial_number(cert.serial_number) is not None:
            raise Rejected('trust' if cert in [authority(c) for c,_ in ISSUERS] else 'revoked')
        return cached.public_bytes(Encoding.DER)
    except Rejected as exc:
        exc.stage = stage
        raise
    except Exception as exc:
        reason = ('timeout' if isinstance(exc, TimeoutError) else
                  'offline' if isinstance(exc, (OSError, IncompleteRead)) else 'other')
        error = Rejected('unavailable', reason)
        error.stage = stage
        raise error from None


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
