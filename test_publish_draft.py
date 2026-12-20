"""Ensayo aislado del publicador con un acta ficticia y sin SMTP."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from flask import Flask
from db import get_db, init_db


class PublishTest(unittest.TestCase):
    def setUp(self):
        import publish_draft
        self.pub = publish_draft
        td = self.enterContext(tempfile.TemporaryDirectory())
        app = Flask(__name__)
        app.config.update(DATABASE=td+'/test.db', UPLOAD_FOLDER=td)
        self.enterContext(app.app_context())
        init_db()
        self.path = Path(td)
        self.emails = ['a@example.invalid', 'b@example.invalid']
        self.files = [('A', self.emails, 'A.pdf', b'fake', 'digest')]
        self.people = dict(zip(self.emails, ['Uno', 'Dos']))

    def test_window(self):
        now = datetime.now(timezone.utc)
        self.pub.check_time(now, now)
        for seconds in (-1, 900):
            with self.assertRaises(ValueError):
                self.pub.check_time(now, now + timedelta(seconds=seconds))

    def test_once_and_rollback(self):
        from unittest.mock import patch
        with patch('actas.catalog', return_value=([], [], 'v')), patch('actas.draft_index', return_value={'version':'v'}):
            with self.assertRaises(ValueError):
                self.pub.commit_batch('key', self.files * 2, self.people, self.emails[1])
            self.assertFalse(list(self.path.glob('*.pdf')))
            _, notices = self.pub.commit_batch('key', self.files, self.people, self.emails[1])
            self.assertEqual(list(notices), self.emails[:1])
            with get_db() as db:
                from remind_actas import pending
                self.assertEqual([r['user_email'] for r in pending(db, 'scheduled-key')], self.emails[:1])
                self.assertEqual(db.execute("SELECT user_email FROM signatures WHERE status='FENICIA'").fetchone()[0],
                                 self.emails[1])
            with self.assertRaises(ValueError):
                self.pub.commit_batch('key', self.files, self.people, self.emails[1])
            with get_db() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM signatures').fetchone()[0], 2)
