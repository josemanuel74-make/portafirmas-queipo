"""Recordatorio único por destinatario de un lote oficial programado."""
import argparse
from datetime import datetime, timezone
import json
import re

from actas_email import actas_message, REPLY_TO
from db import get_db
from mail_service import send_email


def pending(db, batch, email=None):
    query = """SELECT DISTINCT s.user_email, a.grupo, d.id FROM actas_sent a
               JOIN documents d ON d.id=a.doc_id
               JOIN signatures s ON s.document_id=d.id
               WHERE a.batch=? AND s.status='PENDING'"""
    params = [batch]
    if email is not None:
        query += ' AND s.user_email=?'
        params.append(email)
    return db.execute(query, params).fetchall()


def remind(batch, active):
    with get_db() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute("SELECT 1 FROM audit_logs WHERE target_id=? AND action='actas_enviadas'",
                          (batch,)).fetchone():
            raise ValueError('No consta el envío inicial completo')
        if db.execute("SELECT 1 FROM audit_logs WHERE target_id=? AND action='inicio_recordatorio'",
                      (batch,)).fetchone():
            return 0, 0
        recipients = sorted({row['user_email'] for row in pending(db, batch)
                             if row['user_email'] in active and row['user_email'].endswith('@edumelilla.es')})
        db.execute("""INSERT INTO audit_logs(actor_type,action,target_type,target_id)
                      VALUES ('system','inicio_recordatorio','lote',?)""", (batch,))
    sent = 0
    failed = []
    for email in recipients:
        with get_db() as db:
            groups = [row['grupo'] for row in pending(db, batch, email)]
        if not groups:
            continue
        subject, body, html = actas_message(groups)
        if send_email(email, 'Recordatorio · ' + subject, body, html, reply_to=REPLY_TO):
            sent += 1
        else:
            failed.append(email)
    with get_db() as db:
        db.execute("""INSERT INTO audit_logs(actor_type,action,target_type,target_id,details_json)
                      VALUES ('system','recordatorio_actas','lote',?,?)""",
                   (batch, json.dumps(dict(enviados=sent, avisos_fallidos=failed))))
    return sent, len(failed)


def main():
    from app import app, get_allowed_user_map
    from publish_draft import check_time
    parser = argparse.ArgumentParser()
    parser.add_argument('--key', required=True)
    parser.add_argument('--at', type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    if not re.fullmatch('[a-f0-9]{64}', args.key):
        parser.error('Referencia de lote incorrecta')
    check_time(args.at, datetime.now(timezone.utc))
    with app.app_context():
        sent, failed = remind('scheduled-' + args.key, get_allowed_user_map())
    print('Recordatorios enviados', sent, 'Fallidos', failed)
    if failed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
