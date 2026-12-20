import json
import sqlite3
from contextlib import contextmanager

from flask import current_app, request


@contextmanager
def get_db():
    conn = sqlite3.connect(current_app.config['DATABASE'])
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS actas_sent(
            doc_id TEXT PRIMARY KEY, digest TEXT NOT NULL, batch TEXT NOT NULL, grupo TEXT NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS actas_digest ON actas_sent(digest)")
        conn.execute("""CREATE TABLE IF NOT EXISTS roster_changes (
            id INTEGER PRIMARY KEY, email TEXT NOT NULL, profile TEXT NOT NULL
        )""")
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                total_signatures INTEGER DEFAULT 0,
                current_signed_filename TEXT,
                current_revision INTEGER DEFAULT 0
            )
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS signatures (
                id TEXT PRIMARY KEY,
                document_id TEXT,
                user_name TEXT NOT NULL,
                user_email TEXT NOT NULL,
                status TEXT DEFAULT 'PENDING',
                signature_date TIMESTAMP,
                FOREIGN KEY (document_id) REFERENCES documents (id)
            )
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS login_tokens (
                email TEXT PRIMARY KEY,
                token TEXT NOT NULL,
                expires_at TIMESTAMP NOT NULL
            )
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                actor_type TEXT NOT NULL,
                actor_id TEXT,
                action TEXT NOT NULL,
                target_type TEXT,
                target_id TEXT,
                status TEXT DEFAULT 'SUCCESS',
                ip_address TEXT,
                user_agent TEXT,
                details_json TEXT
            )
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS intermediate_store (
                id TEXT PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                payload TEXT NOT NULL
            )
            '''
        )
        conn.execute('''CREATE TABLE IF NOT EXISTS access_codes (
            role TEXT, email TEXT, browser TEXT, code TEXT, expires INTEGER, tries INTEGER,
            sent INTEGER, count INTEGER, PRIMARY KEY(role,email))''')
        conn.execute('''CREATE TABLE IF NOT EXISTS access_limits (
            client TEXT PRIMARY KEY, hits INTEGER, until_ts INTEGER)''')
        existing_columns = {
            row['name'] for row in conn.execute("PRAGMA table_info(documents)").fetchall()
        }
        if 'current_signed_filename' not in existing_columns:
            conn.execute('ALTER TABLE documents ADD COLUMN current_signed_filename TEXT')
        if 'current_revision' not in existing_columns:
            conn.execute('ALTER TABLE documents ADD COLUMN current_revision INTEGER DEFAULT 0')
        conn.commit()


def fetch_one(query, params=()):
    with get_db() as conn:
        return conn.execute(query, params).fetchone()


def fetch_all(query, params=()):
    with get_db() as conn:
        return conn.execute(query, params).fetchall()


def log_audit_event(action, actor_type, actor_id=None, target_type=None, target_id=None, status='SUCCESS', details=None):
    details_json = json.dumps(details or {}, ensure_ascii=False)
    with get_db() as conn:
        conn.execute(
            '''
            INSERT INTO audit_logs (
                actor_type, actor_id, action, target_type, target_id, status,
                ip_address, user_agent, details_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                actor_type,
                actor_id,
                action,
                target_type,
                target_id,
                status,
                request.headers.get('X-Forwarded-For', request.remote_addr),
                request.headers.get('User-Agent', ''),
                details_json,
            ),
        )
        conn.commit()
