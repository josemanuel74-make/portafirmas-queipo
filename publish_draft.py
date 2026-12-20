"""One-shot publication of a reviewed draft. Without --publish only validate."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os

import actas
from actas_email import REPLY_TO
from app import app, configured_account
from db import get_db
import fenicia_slots as slots
import fp_actas


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_time(when, now):
    require(when.tzinfo is not None and 0 <= (now - when).total_seconds() < 900,
            'Fuera de la ventana programada')


def prepare():
    draft = actas.draft_index()
    users, _, version = actas.catalog()
    director = actas.director_email(users)
    require(director and version == draft['version'], 'Ha cambiado el directorio')
    people = {u['email']: u['nombre'] for u in users}
    seen, recipients, files = set(), set(), []
    for item in draft['files']:
        data = actas.draft_pdf(item)
        raw = fp_actas.original(data)
        digest = hashlib.sha256(raw).hexdigest()
        group = item['group']
        require(digest not in seen and b'/ByteRange' not in data, 'Acta repetida o firmada')
        seen.add(digest)
        text = actas.pdf_text(raw)
        plan = fp_actas.plan(text, users, director)
        require(plan['group'] == group if plan else group in actas.detect(text, [group]),
                'Grupo distinto al revisado')
        emails = sorted(u['email'] for u in users if group in u['groups'] or u['email'] == director)
        boxes = slots.positions(data)
        code, rules = slots.exceptions_for(text, boxes)
        occupied = set()
        for email in emails:
            require(email.endswith('@edumelilla.es'), 'Correo no institucional')
            box = (rules[email][0] if code == group and email in rules
                   else slots.slot_for(boxes, people[email], email == director))
            require(box, 'Falta una casilla')
            pos = (box['page'], box['x'], box['y'])
            require(pos not in occupied, 'Casilla repetida')
            occupied.add(pos)
        recipients.update(emails)
        files.append((group, emails, item['name'], data, digest))
    for user in users:
        if user['email'] in recipients:
            configured_account(user)
    size = (len(files), len(recipients), sum(len(f[1]) for f in files))
    require(size == (66, 148, 865), 'Reparto distinto del aprobado')
    # La referencia aprobada identifica el conjunto de firmantes de ambos sistemas.
    local = [email for f in files for email in f[1] if email != director]
    require(all(director in f[1] and len(f[1]) > 1 for f in files)
            and (len(set(local)), len(local)) == (147, 799), 'Revisar reparto de firmas')
    print('Portafirmas: 147 avisos, 799 firmas. Dirección en Fenicia: 66 firmas.')
    key = hashlib.sha256(json.dumps([draft, fp_actas.version(), REPLY_TO,
        app.config['PUBLIC_BASE_URL'], [(f[0], f[1]) for f in files]], sort_keys=True).encode()).hexdigest()
    print('Actas, personas y firmas totales', size, 'Referencia', key, flush=True)
    return key, files, people, director


def commit_batch(key, files, people, director):
    batch = 'scheduled-' + key
    notifications = defaultdict(list)
    paths = []
    try:
        with get_db() as db:
            db.execute('BEGIN IMMEDIATE')
            require(not db.execute('SELECT 1 FROM audit_logs WHERE target_id=?', (batch,)).fetchone(),
                    'Lote ya registrado')
            require(actas.catalog()[2] == actas.draft_index()['version'], 'Directorio modificado')
            for group, emails, name, data, digest in files:
                require(not actas.already_sent(db, digest), 'Acta ya enviada')
                actas.store_acta(db, batch, paths, notifications, people, director, group,
                                 emails, name, data, digest, 'programacion', external=True)
            require(director not in notifications, 'Dirección debe firmar en Fenicia')
            db.execute("""INSERT INTO audit_logs(actor_type,actor_id,action,target_type,target_id,details_json)
                          VALUES ('system',?,'direccion_fenicia','lote',?,?)""",
                       (director, batch, json.dumps({'total': len(files)})))
            db.execute("""INSERT INTO audit_logs(actor_type,action,target_type,target_id)
                          VALUES ('system','lote_programado','lote',?)""", (batch,))
    except Exception:
        for path in paths:
            path.unlink(missing_ok=True)
        raise
    return batch, notifications


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--publish')
    parser.add_argument('--at', type=datetime.fromisoformat)
    args = parser.parse_args()
    require(not app.config['SEND_ENABLED'], 'Revisar el estado de los envíos manuales')
    require(all(os.getenv(k) for k in ('SMTP_USER', 'SMTP_PASS')), 'Correo sin configurar')
    if args.publish:
        require(args.at, 'Falta la fecha')
        check_time(args.at, datetime.now(timezone.utc))
    prepared = prepare()
    if not args.publish:
        return
    require(args.publish == prepared[0], 'El lote ha cambiado')
    check_time(args.at, datetime.now(timezone.utc))
    batch, notifications = commit_batch(*prepared)
    with ThreadPoolExecutor(max_workers=3) as pool:
        failures = [email for email, ok in zip(notifications, pool.map(actas.notify, notifications.items())) if not ok]
    with get_db() as db:
        db.execute("""INSERT INTO audit_logs(actor_type,action,target_type,target_id,details_json)
                      VALUES ('system','actas_enviadas','lote',?,?)""",
                   (batch, json.dumps(dict(actas=len(prepared[1]), avisos_fallidos=failures))))
    print('Avisos fallidos', len(failures))
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    with app.app_context():
        main()
