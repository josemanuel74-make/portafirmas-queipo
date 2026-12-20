"""Acceso por correo con códigos de uso único y límites compartidos entre procesos."""
import hmac
import secrets
import time

from flask import current_app, jsonify, request, session

from db import get_db, log_audit_event
from mail_service import send_login_code_email
from security import error_response, normalize_email
from user_directory import get_allowed_user_map


def digest(*values):
    return hmac.digest(current_app.secret_key.encode(), '\n'.join(values).encode(), 'sha256').hex()


def authenticate(role, verify=False):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('email'), str):
        return error_response('Introduce tu correo institucional.')
    email = normalize_email(data['email'])
    if len(email) > 254 or not email.isascii():
        return error_response('Comprueba el correo.')
    allowed = current_app.config['ADMIN_EMAILS'] if role == 'admin' else get_allowed_user_map()
    eligible = email in allowed
    generic = 'Si tienes acceso, recibirás un código en tu correo institucional.'
    now = int(time.time())
    invalid = 'Código incorrecto, agotado o caducado.'
    token = str(data.get('token', '')).strip()
    browser = session.setdefault('challenge', secrets.token_urlsafe(24))
    with get_db() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM access_codes WHERE expires <= ?', (now,))
        db.execute('DELETE FROM access_limits WHERE until_ts <= ?', (now,))
        client = digest(request.remote_addr or '', str(verify))
        db.execute("""INSERT INTO access_limits VALUES (?,1,?)
                      ON CONFLICT(client) DO UPDATE SET hits=hits+1""", (client, now+600))
        hits = db.execute('SELECT hits FROM access_limits WHERE client=?', (client,)).fetchone()[0]
        if hits > (120 if verify else 60):
            return error_response('Demasiados intentos. Espera diez minutos.', 429)
        row = db.execute('SELECT * FROM access_codes WHERE role=? AND email=?', (role,email)).fetchone()
        if verify:
            if not eligible or not row or row['tries'] >= 5 or row['browser'] != browser:
                return error_response(invalid, 401)
            if not hmac.compare_digest(row['code'], digest(role,email,browser,token)):
                db.execute('UPDATE access_codes SET tries=tries+1 WHERE role=? AND email=?', (role,email))
                return error_response(invalid, 401)
            db.execute('UPDATE access_codes SET code=?,tries=5 WHERE role=? AND email=?', ('',role,email))
        else:
            if not eligible or (row and (row['sent']+60 > now or row['count'] >= 3)):
                return jsonify(status='success', message=generic)
            size = 8 if role == 'admin' else 6
            token = ''.join(secrets.choice('0123456789') for _ in range(size))
            code = digest(role,email,browser,token)
            db.execute("""INSERT OR REPLACE INTO access_codes
                          (role,email,browser,code,expires,tries,sent,count) VALUES (?,?,?,?,?,0,?,?)""",
                       (role,email,browser,code,now+600,now,row['count']+1 if row else 1))
    if not verify:
        sent = send_login_code_email(email, token, role)
        if not sent:
            with get_db() as db:
                db.execute("UPDATE access_codes SET code='',tries=5 WHERE code=?", (code,))
        log_audit_event('request_login_code', role, email, status='SUCCESS' if sent else 'FAILURE')
        return jsonify(status='success', message=generic)
    csrf = session.get('csrf_token')
    session.clear()
    session.permanent = True
    if role == 'admin':
        session.update(admin_username=email, admin_since=now, is_admin=True)
    else:
        session.update(user_email=email, csrf_token=csrf)
    log_audit_event('admin_login' if role == 'admin' else 'verify_login_code', role, email)
    return jsonify(status='success')
