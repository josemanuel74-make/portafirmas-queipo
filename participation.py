"""Seguimiento docente del lote de actas. Solo lectura, sin datos de alumnos."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from db import get_db


def local_time(value):
    if not value:
        return '—'
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc).astimezone(
        ZoneInfo('Europe/Madrid')).strftime('%d/%m/%Y %H:%M')


def participation(batch=None):
    with get_db() as db:
        db.execute('BEGIN')
        batches = [dict(r) for r in db.execute("""
            SELECT a.batch, COUNT(*) AS total,
                   COALESCE((SELECT MIN(created_at) FROM audit_logs
                             WHERE target_id=a.batch AND action='lote_programado'),
                            MIN(d.upload_date)) AS start
            FROM actas_sent a JOIN documents d ON d.id=a.doc_id
            WHERE d.id NOT LIKE 'prueba-%' AND a.batch NOT LIKE 'prueba-%'
            GROUP BY a.batch ORDER BY start DESC, a.batch
        """)]
        if not batches:
            return None
        for b in batches:
            b['label'] = local_time(b['start'])
        current = next((b for b in batches if b['batch'] == batch), batches[0])
        people = {}
        for r in db.execute("""
            SELECT s.user_email,s.user_name,s.status,a.grupo
            FROM signatures s JOIN actas_sent a ON a.doc_id=s.document_id
            JOIN documents d ON d.id=a.doc_id
            WHERE a.batch=? AND d.id NOT LIKE 'prueba-%' AND s.status IN ('PENDING','SIGNED')
            ORDER BY a.grupo
        """, (current['batch'],)):
            p = people.setdefault(r['user_email'], dict(name=r['user_name'], pending=[],
                                  signed=0, login=None, errors=0, last_error=None, activity=False))
            if r['status'] == 'SIGNED':
                p['signed'] += 1
            else:
                p['pending'].append(r['grupo'])
        for r in db.execute("""
            SELECT l.actor_id,l.created_at,l.action,l.status,s.status AS assignment
            FROM audit_logs l LEFT JOIN signatures s ON s.id=l.target_id
              AND l.target_type='signature' AND l.actor_id=s.user_email
              AND s.document_id NOT LIKE 'prueba-%'
            WHERE l.actor_type='signer' AND l.created_at>=?
              AND l.action IN ('verify_login_code','signature_rejected','sign_document','autofirma_error')
            ORDER BY l.created_at,l.id
        """, (current['start'],)):
            p = people.get(r['actor_id'])
            if not p:
                continue
            if r['action'] == 'verify_login_code':
                if r['status'] == 'SUCCESS':
                    p['login'] = r['created_at']
            else:
                # Una sesión anterior o una firma en un documento sustituido
                # también acreditan actividad, aunque el acta nueva esté pendiente.
                p['activity'] = True
                if r['status'] == 'FAILURE' and r['assignment'] == 'PENDING':
                    p['errors'] += 1
                    p['last_error'] = r['created_at']

    groups = {key: [] for key in ('entered','errors','absent','partial','complete')}
    for p in people.values():
        if not p['pending']:
            key = 'complete'
        elif p['errors']:
            key = 'errors'
        elif p['signed']:
            key = 'partial'
        elif p['login'] or p['activity']:
            key = 'entered'
        else:
            key = 'absent'
        p['access'] = local_time(p['login']) if p['login'] or not p['activity'] else 'Actividad registrada'
        p['failure'] = local_time(p['last_error'])
        groups[key].append(p)
    for rows in groups.values():
        rows.sort(key=lambda p: (-p['errors'], -len(p['pending']), p['name'].casefold()))
    return dict(batches=batches, current=current, groups=groups, total=len(people))
