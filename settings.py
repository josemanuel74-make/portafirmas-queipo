import os
from datetime import timedelta

from dotenv import load_dotenv


load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def apply_app_config(app):
    app.config['HOST'] = os.environ.get('HOST', '0.0.0.0')
    app.config['PORT'] = int(os.environ.get('PORT', 5002))
    app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'uploads')
    app.config['SIGNED_FOLDER'] = os.path.join(BASE_DIR, 'signed_docs')
    app.config['DATABASE'] = os.path.join(BASE_DIR, 'portafirmas.db')
    app.config['USER_SOURCE_FILE'] = os.path.join(BASE_DIR, 'usuarios.xls')
    app.config['GROUP_SOURCE_FILE'] = os.path.join(BASE_DIR, 'profesores-grupo.xlsx')
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-12345')
    app.config['MAX_CONTENT_LENGTH'] = 256 * 1024 * 1024
    app.config['MAX_FORM_MEMORY_SIZE'] = 256 * 1024 * 1024
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)
    app.config['ALLOWED_EXTENSIONS'] = {'pdf'}
    app.config['ADMIN_USERNAME'] = os.environ.get('ADMIN_USERNAME', 'admin')
    app.config['ADMIN_PASSWORD'] = os.environ.get('ADMIN_PASSWORD', 'dev-admin-change-me')
    app.config['ADMIN_PASSWORD_HASH'] = os.environ.get('ADMIN_PASSWORD_HASH', '')
    app.config['PUBLIC_BASE_URL'] = os.environ.get('PUBLIC_BASE_URL', 'http://127.0.0.1:5002').rstrip('/')


def ensure_storage_dirs(app):
    for folder in (app.config['UPLOAD_FOLDER'], app.config['SIGNED_FOLDER']):
        os.makedirs(folder, exist_ok=True)
