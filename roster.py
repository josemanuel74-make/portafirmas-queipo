import json
import re
from flask import Blueprint, jsonify, render_template, request, session
from db import get_db, log_audit_event
from security import admin_required, require_admin_api, error_response
from user_directory import directory_rows

roster = Blueprint('roster', __name__)


@roster.get('/profesorado')
@admin_required
def page():
    return render_template('profesorado.html')


def clean(value, size=120):
    if not isinstance(value, str) or len(value) > size or any(c in value for c in '<>'):
        raise ValueError('Revisa la longitud y los caracteres de los campos.')
    return ' '.join(value.split())


def tags(value):
    return sorted(set(filter(None, ((clean(v, 50) if v.strip()!='AULA ABIERTA' else 'Aula Abierta') for v in clean(value, 1500).upper().split(',')))))


def change(users, data):
    action = data.get('action')
    email = clean(data.get('email'), 254).lower()
    if not re.fullmatch(r'[a-z0-9_%+-]+(?:[.][a-z0-9_%+-]+)*@edumelilla[.]es', email):
        raise ValueError('Usa un correo válido de @edumelilla.es.')
    user = users.get(email)
    if action == 'add':
        if user:
            raise ValueError('El correo ya existe. Busca la ficha para editarla o reactivarla.')
        user = users[email] = dict(email=email, active=True, cover='')
    if not user:
        raise ValueError('No se encuentra la ficha.')
    if action in ('edit', 'add'):
        tutors = tags(data.get('tutors'))
        groups = sorted(set(tags(data.get('groups'))) | set(tutors))
        name = clean(data.get('nombre'))
        if not name:
            raise ValueError('Indica el nombre del docente.')
        user.update(nombre=name, department=clean(data.get('department')), groups=groups, tutors=tutors)
    elif action == 'restore':
        user.update(active=True, cover='')
    elif action in ('disable', 'cover'):
        if not user['active'] or any(u['cover'] == email for u in users.values()):
            raise ValueError('Finaliza primero las sustituciones de este docente.')
        other = clean(data.get('cover', '')) if action == 'cover' else ''
        if action == 'cover' and (other == email or not users.get(other, {}).get('active')):
            raise ValueError('Elige otro docente activo.')
        user.update(active=False, cover=other)
    else:
        raise ValueError('Operación no válida.')
    return user


@roster.route('/api/profesorado', methods=['GET', 'POST'])
def api():
    error = require_admin_api()
    if error:
        return error
    with get_db() as db:
        if request.method == 'POST':
            db.execute('BEGIN IMMEDIATE')
        version = db.execute('SELECT COUNT(*) FROM roster_changes').fetchone()[0]
        users = directory_rows(db)
        if request.method == 'POST':
            data = request.get_json(silent=True)
            if not isinstance(data, dict) or data.get('version') != version:
                return error_response('El listado ha cambiado. Recarga la página.', 409)
            try:
                user = change(users, data)
            except ValueError as exc:
                return error_response(str(exc))
            db.execute('INSERT INTO roster_changes(email, profile) VALUES (?,?)',
                       (user['email'], json.dumps(user, ensure_ascii=False)))
            if not user['active']:
                db.execute("DELETE FROM access_codes WHERE role='signer' AND email=?", (user['email'],))
            version += 1
    if request.method == 'POST':
        log_audit_event('profesorado_'+data['action'], 'admin', session.get('admin_username'),
                        'docente', user['email'], details={'sustituto': user['cover']})
    return jsonify(version=version, users=list(users.values()))


@roster.get('/api/horarios')
def schedules():
    error = require_admin_api()
    if error:
        return error
    from pathlib import Path
    path = Path(__file__).with_name('directorio-fenicia.json')
    result = jsonify(json.loads(path.read_text(encoding='utf-8')) if path.exists() else {})
    result.headers['Cache-Control'] = 'private, no-store'
    return result
