from unittest import TestCase
from unittest.mock import Mock, patch

import signature_validation as v


def certificate(*uris, ca='AC_FNMT_Usuarios'):
    cert = Mock(issuer=v.authority(ca).subject)
    points = [Mock(full_name=[v.x509.UniformResourceIdentifier(uri)]) for uri in uris]
    cert.extensions.get_extension_for_class.return_value.value = points
    return cert


class PathsTest(TestCase):
    def test_web(self):
        for uri in ('http://WWW.CERT.FNMT.ES:80/crlsacusu/CRLU45.crl',
                    'https://www.cert.fnmt.es:443/crlsacusu/CRLU%34%35.crl',
                    'http://www.cert.fnmt.es./crlsacusu/CRLU45.crl'):
            self.assertEqual(v.public_path(certificate(uri)), '/crlsacusu/CRLU45.crl')

    def test_directory_mapping(self):
        for ca, uri, path in (
                ('AC_FNMT_Usuarios','ldap://ldapusu.cert.fnmt.es/cn=CRLU2615,CN=AC%20FNMT%20Usuarios?certificateRevocationList;binary','/crlsacusu/CRLU2615.crl'),
                ('AC_Sector_Publico','ldap://ldapsp.cert.fnmt.es:389/CN=CRL150,cn=AC%20Sector%20Publico','/crlsacsp/CRL150.crl')):
            self.assertEqual(v.public_path(certificate(uri, ca=ca)), path)
            self.assertEqual(v.public_path(certificate(uri, 'http://www.cert.fnmt.es'+path, ca=ca)), path)

    def test_no_external_destination(self):
        for uri in ('https://www.cert.fnmt.es.example/crlsacusu/CRLU12.crl',
                    'http://www.cert.fnmt.es:81/foo/CRLU1.crl',
                    'http://www.cert.fnmt.es/foo%2fCRLU1.crl',
                    'http://www.cert.fnmt.es/%2e%2e/test.crl',
                    'ldap://ldapsp.cert.fnmt.es/CN=CRL12',
                    'ldap://ldapusu.cert.fnmt.es/CN=CRLU12bad'):
            with self.assertRaises(v.Rejected):
                v.public_path(certificate(uri))

    def test_ambiguous(self):
        with self.assertRaises(v.Rejected) as exc:
            v.public_path(certificate(*['ldap://ldapusu.cert.fnmt.es/CN=CRLU'+x for x in ('1','2')]))
        self.assertEqual(exc.exception.diagnostic, 'path_conflict')

    def test_unavailable_stays_blocked(self):
        cert = certificate('https://www.cert.fnmt.es/unknown')
        with patch.object(v, 'fetch_crl') as fetch, self.assertRaises(v.Rejected) as exc:
            v.current_crl(cert, v.authority('AC_FNMT_Usuarios'))
        self.assertEqual((exc.exception.stage, exc.exception.diagnostic), ('personal','path_format'))
        fetch.assert_not_called()
