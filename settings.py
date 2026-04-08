import os
from datetime import timedelta

from dotenv import load_dotenv


load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def apply_app_config(app):
    app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'uploads')
    app.config['SIGNED_FOLDER'] = os.path.join(BASE_DIR, 'signed_docs')
    app.config['DATABASE'] = os.path.join(BASE_DIR, 'portafirmas.db')
    app.config['USER_SOURCE_FILE'] = os.path.join(BASE_DIR, 'usuarios.xls')
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-12345')
    app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)
    app.config['ALLOWED_EXTENSIONS'] = {'pdf'}
    app.config['ADMIN_USERNAME'] = os.environ.get('ADMIN_USERNAME', 'admin')
    app.config['ADMIN_PASSWORD'] = os.environ.get('ADMIN_PASSWORD', 'dev-admin-change-me')
    app.config['ADMIN_PASSWORD_HASH'] = os.environ.get('ADMIN_PASSWORD_HASH', '')


def ensure_storage_dirs(app):
    for folder in (app.config['UPLOAD_FOLDER'], app.config['SIGNED_FOLDER']):
        os.makedirs(folder, exist_ok=True)
