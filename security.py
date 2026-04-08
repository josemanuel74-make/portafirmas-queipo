import hmac
import os
import secrets
from functools import wraps

from flask import current_app, jsonify, render_template, request, session
from werkzeug.security import check_password_hash


def sanitize_filename(filename):
    name, ext = os.path.splitext(filename)
    name = name.replace(' ', '_')
    safe_name = "".join([char for char in name if char.isalnum() or char in ('_', '-')]).rstrip()
    return f"{safe_name}{ext.lower()}"


def normalize_email(value):
    return (value or '').strip().lower()


def allowed_file(filename):
    allowed_extensions = current_app.config['ALLOWED_EXTENSIONS']
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_extensions


def error_response(message, status_code=400):
    return jsonify({"error": message}), status_code


def get_csrf_token():
    token = session.get('csrf_token')
    if not token:
        token = secrets.token_urlsafe(32)
        session['csrf_token'] = token
    return token


def validate_csrf():
    expected = session.get('csrf_token')
    received = request.headers.get('X-CSRF-Token', '')
    if not expected or not received or not hmac.compare_digest(received, expected):
        return error_response("CSRF token inválido", 403)
    return None


def is_admin_authenticated():
    return session.get('is_admin') is True


def require_admin_api():
    if not is_admin_authenticated():
        return error_response("Admin authentication required", 401)
    return None


def admin_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not is_admin_authenticated():
            next_path = request.path
            return render_template('admin_login.html', next_path=next_path), 401
        return view_func(*args, **kwargs)
    return wrapped


def check_admin_password(password):
    password_hash = current_app.config.get('ADMIN_PASSWORD_HASH', '')
    if password_hash:
        return check_password_hash(password_hash, password)
    expected_password = current_app.config['ADMIN_PASSWORD']
    return hmac.compare_digest(password, expected_password)
