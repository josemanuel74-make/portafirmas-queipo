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


class DirectoryPointsTest(TestCase):
    def point(self, value, *, relative=False, indirect=False, ca='AC_FNMT_Usuarios'):
        x = v.x509
        cn = x.NameAttribute(x.NameOID.COMMON_NAME, value)
        point = x.DistributionPoint(
            full_name=None if relative else [x.DirectoryName(x.Name([cn]))],
            relative_name=x.RelativeDistinguishedName([cn]) if relative else None,
            reasons=None, crl_issuer=[x.DirectoryName(v.authority(ca).subject)] if indirect else None)
        cert = certificate(ca=ca)
        cert.extensions.get_extension_for_class.return_value.value = x.CRLDistributionPoints([point])
        return cert

    def test_directory_and_relative(self):
        for relative in (False, True):
            self.assertEqual(v.public_path(self.point('CRLU2615', relative=relative)),
                             '/crlsacusu/CRLU2615.crl')
            self.assertEqual(v.public_path(self.point('crl150', relative=relative, ca='AC_Sector_Publico')),
                             '/crlsacsp/CRL150.crl')

    def test_directory_limits(self):
        for cert in (self.point('CRL150'), self.point('CRLU1/other'), self.point('CRLU1', indirect=True),
                     self.point('CRLU12', ca='AC_Sector_Publico'), self.point('UNKNOWN', relative=True)):
            with self.assertRaises(v.Rejected):
                v.public_path(cert)

    def test_ldap_variants(self):
        for uri in ('ldaps://ldapusu.cert.fnmt.es:636/CN%20=%20CRLU2615,CN=AC',
                    'ldap://ldapusu.cert.fnmt.es/2.5.4.3=CRLU2615;CN=AC',
                    'URI:ldap://ldapusu.cert.fnmt.es/CN=CRLU2615',
                    'http%3A%2F%2Fwww.cert.fnmt.es%2Fcrlsacusu%2FCRLU2615.crl'):
            self.assertEqual(v.public_path(certificate(uri)), '/crlsacusu/CRLU2615.crl')

    def test_no_raw_data_in_diagnostic(self):
        for uri, diag in [('ldap://other.invalid/cn=CRLU1','path_ldap'),
                          ('ftp://other.invalid/test','path_protocol'), ('unknown','path_no_scheme')]:
            with self.assertRaises(v.Rejected) as error:
                v.public_path(certificate(uri))
            self.assertEqual(error.exception.diagnostic, diag)

    def test_revocation_check_after_mapping(self):
        now = v.datetime.now(v.timezone.utc)
        from datetime import timedelta
        ca = v.authority('AC_FNMT_Usuarios')
        crl = Mock(issuer=ca.subject, last_update_utc=now-timedelta(minutes=2),
                   next_update_utc=now+timedelta(minutes=5))
        with patch.dict(v._cache,clear=True), patch.object(v, 'fetch_crl', return_value=crl) as fetch:
            with self.assertRaises(v.Rejected) as err:
                v.current_crl(self.point('CRLU2615'), ca)
            self.assertEqual(err.exception.reason, 'revoked')
            fetch.assert_called_once_with('/crlsacusu/CRLU2615.crl')


class PersonalLdapTest(TestCase):
    def test_distinct_series(self):
        for name in ('CRL2615', 'CRLU2615', 'CRL001'):
            uri = ('ldap://ldapusu.cert.fnmt.es/cn=' + name.lower() +
                   ',cn=AC%20FNMT%20Usuarios,ou=CERES,o=FNMT-RCM,c=ES'
                   '?certificateRevocationList;binary?base?objectclass=cRLDistributionPoint')
            self.assertEqual(v.public_path(certificate(uri)), '/crlsacusu/' + name + '.crl')

    def test_reject_ambiguous_or_foreign(self):
        base = 'ldap://ldapusu.cert.fnmt.es/cn='
        for cert in (certificate(base+'CRL1',base+'CRLU1'),
                     certificate(base+'CRL1',ca='AC_Sector_Publico'),
                     certificate(base+'CRL1%2Fmore'),
                     certificate('ldap://other.invalid/cn=CRL1')):
            with self.assertRaises(v.Rejected):
                v.public_path(cert)

    def test_revoked_legacy(self):
        now = v.datetime.now(v.timezone.utc)
        from datetime import timedelta
        ca = v.authority('AC_FNMT_Usuarios')
        cert = certificate('ldap://ldapusu.cert.fnmt.es/cn=CRL2615')
        crl = Mock(issuer=ca.subject,last_update_utc=now-timedelta(minutes=1),
                   next_update_utc=now+timedelta(minutes=1))
        with patch.dict(v._cache,clear=True), patch.object(v,'fetch_crl',return_value=crl) as fetch:
            with self.assertRaises(v.Rejected) as err:
                v.current_crl(cert,ca)
            self.assertEqual(err.exception.reason,'revoked')
            fetch.assert_called_once_with('/crlsacusu/CRL2615.crl')
