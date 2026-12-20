"""Borrador privado. PDF sintéticos, sin base de producción ni correo."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from werkzeug.datastructures import FileStorage
import actas


class DraftTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        folder = patch.object(actas, 'DRAFT', root)
        folder.start()
        self.addCleanup(folder.stop)
        self.raw = b'%PDF-1.4\n%%EOF'
        self.copy = self.raw + b'\ncasillas\n%%EOF'
        self.digest = hashlib.sha256(self.copy).hexdigest()
        self.pdf = root / (self.digest + '.pdf')
        self.pdf.write_bytes(self.copy)
        item = dict(sha=self.digest, source=hashlib.sha256(self.raw).hexdigest())
        (root / 'index.json').write_text(json.dumps(dict(version='1', files=[item])))

    def read(self, data, version='1'):
        with patch.object(actas, 'catalog', return_value=([], [], version)):
            return actas.read_pdf(FileStorage(io.BytesIO(data), filename='grupo.pdf'))

    def test_same_digest_with_or_without_boxes(self):
        for data in (self.raw, self.copy):
            self.assertEqual(self.read(data), (self.copy, self.digest))

    def test_no_replacement_by_filename(self):
        data = self.raw + b'\ndistinto\n%%EOF'
        self.assertEqual(self.read(data)[0], data)

    def test_changed_directory(self):
        with self.assertRaises(ValueError):
            self.read(self.copy, '2')

    def test_tampered_copy(self):
        self.pdf.write_bytes(self.raw)
        with self.assertRaises(ValueError):
            self.read(self.raw)
