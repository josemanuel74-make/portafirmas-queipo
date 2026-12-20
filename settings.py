import os
from datetime import timedelta

from dotenv import load_dotenv


load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def apply_app_config(app):
    app.config['HOST'] = os.environ.get('HOST', '127.0.0.1')
    app.config['PORT'] = int(os.environ.get('PORT', 5002))
    app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'uploads')
    app.config['SIGNED_FOLDER'] = os.path.join(BASE_DIR, 'signed_docs')
    app.config['DATABASE'] = os.path.join(BASE_DIR, 'portafirmas.db')
    app.config['USER_SOURCE_FILE'] = os.path.join(BASE_DIR, 'usuarios.xls')
    app.config['GROUP_SOURCE_FILE'] = os.path.join(BASE_DIR, 'profesores-grupo.xlsx')
    app.config['SECRET_KEY'] = os.environ['SECRET_KEY']
    app.config['MAX_CONTENT_LENGTH'] = 256 * 1024 * 1024
    app.config['MAX_FORM_MEMORY_SIZE'] = 256 * 1024 * 1024
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)
    app.config['ALLOWED_EXTENSIONS'] = {'pdf'}
    if len(app.secret_key) < 32 or app.secret_key.startswith('pon_aqui'):
        raise RuntimeError('Configura SECRET_KEY con un secreto aleatorio de al menos 32 caracteres.')
    app.config['ADMIN_EMAILS'] = frozenset(
        e.strip().lower() for e in os.getenv('ADMIN_EMAILS', '').split(',')
        if e.strip().lower().endswith('@edumelilla.es') and e.count('@') == 1)
    app.config['SEND_ENABLED'] = os.getenv('SEND_ENABLED', '0') == '1'
    app.config['PUBLIC_BASE_URL'] = os.environ.get('PUBLIC_BASE_URL', 'http://127.0.0.1:5002').rstrip('/')

    from urllib.parse import urlsplit
    base = urlsplit(app.config['PUBLIC_BASE_URL'])
    if base.hostname not in ('localhost','127.0.0.1') and base.scheme != 'https':
        raise ValueError('Configura una dirección pública HTTPS.')
    app.config.update(SESSION_COOKIE_SECURE=base.scheme == 'https', SESSION_COOKIE_SAMESITE='Lax',
                      SESSION_COOKIE_HTTPONLY=True, TRUSTED_HOSTS=[base.hostname,'localhost','127.0.0.1'])


def ensure_storage_dirs(app):
    for folder in (app.config['UPLOAD_FOLDER'], app.config['SIGNED_FOLDER']):
        os.makedirs(folder, exist_ok=True)
