from datetime import datetime, timedelta
import base64
import fenicia_slots
import fp_actas
import hmac
import json
import os
import secrets
import uuid

from flask import Flask, jsonify, render_template, request, send_from_directory, session

from db import fetch_all, fetch_one, get_db, init_db, log_audit_event
from mail_service import send_login_code_email, send_notification_email
from security import (
    admin_required,
    allowed_file,
    check_admin_password,
    error_response,
    get_csrf_token,
    is_admin_authenticated,
    normalize_email,
    require_admin_api,
    sanitize_filename,
    validate_csrf,
)
from settings import apply_app_config, ensure_storage_dirs
from user_directory import get_allowed_user_map, load_users


from roster import roster
from actas import actas, DIRECTOR_NAME, pdf_text, normalize as normalize_acta

app = Flask(__name__)
app.register_blueprint(roster)
app.register_blueprint(actas)
apply_app_config(app)
ensure_storage_dirs(app)

with app.app_context():
    init_db()


@app.errorhandler(413)
def file_too_large(_error):
    return error_response("Se ha superado el límite de carga. Divide el envío en lotes más pequeños.", 413)


@app.before_request
def enforce_csrf():
    if session.get('user_email') and session['user_email'] not in get_allowed_user_map():
        session.pop('user_email', None)
    if request.path in {'/storage', '/retriever'}:
        return None
    if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        return None
    return validate_csrf()


@app.context_processor
def inject_template_context():
    return {
        "csrf_token": get_csrf_token(),
        "is_admin_authenticated": is_admin_authenticated(),
        "admin_username": session.get('admin_username', ''),
    }


def get_signature_for_session(sig_id):
    current_user = session.get('user_email')
    if not current_user:
        return None, error_response("Unauthorized", 401)

    sig = fetch_one('SELECT * FROM signatures WHERE id = ?', (sig_id,))
    if not sig:
        return None, error_response("Signature not found", 404)
    if normalize_email(sig['user_email']) != current_user:
        return None, error_response("Unauthorized", 401)
    return sig, None


def can_access_uploaded_file(filename):
    if is_admin_authenticated():
        return True

    current_user = session.get('user_email')
    if not current_user:
        return False

    doc_id, separator, _rest = filename.partition('_')
    if not separator:
        return False

    row = fetch_one(
        '''
        SELECT 1
        FROM signatures
        WHERE document_id = ? AND user_email = ?
        LIMIT 1
        ''',
        (doc_id, current_user),
    )
    return row is not None


def can_access_signed_file(filename):
    if is_admin_authenticated():
        return True

    current_user = session.get('user_email')
    if not current_user:
        return False

    if '_rev_' in filename:
        doc_id = filename.split('_rev_', 1)[0]
        row = fetch_one(
            '''
            SELECT 1
            FROM signatures
            WHERE document_id = ? AND user_email = ?
            LIMIT 1
            ''',
            (doc_id, current_user),
        )
        return row is not None

    if '_SIGNED_' in filename:
        sig_id = filename.split('_SIGNED_', 1)[0]
        row = fetch_one(
            '''
            SELECT 1
            FROM signatures
            WHERE id = ? AND user_email = ?
            LIMIT 1
            ''',
            (sig_id, current_user),
        )
        return row is not None

    return False


def get_row_value(row, *keys, default=None):
    getter = getattr(row, 'get', None)
    for key in keys:
        try:
            value = row[key]
        except Exception:
            value = None
        if value is not None:
            return value
        if callable(getter):
            value = getter(key)
            if value is not None:
                return value
    return default


def build_original_document_path(doc):
    document_id = get_row_value(doc, 'id', 'doc_id')
    filename = get_row_value(doc, 'filename')
    return os.path.join(app.config['UPLOAD_FOLDER'], f"{document_id}_{filename}")


def build_current_document_path(doc):
    current_signed_filename = get_row_value(doc, 'current_signed_filename')
    if current_signed_filename:
        return os.path.join(app.config['SIGNED_FOLDER'], current_signed_filename)
    return build_original_document_path(doc)


def build_current_document_url(doc):
    current_signed_filename = get_row_value(doc, 'current_signed_filename')
    if current_signed_filename:
        return f"/signed/{current_signed_filename}"
    document_id = get_row_value(doc, 'id', 'doc_id')
    filename = get_row_value(doc, 'filename')
    return f"/uploads/{document_id}_{filename}"


def parse_positive_int(value, default, minimum=1, maximum=500):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(parsed, maximum))


def get_request_param(name, default=''):
    if request.method == 'POST':
        return request.form.get(name, default)
    return request.args.get(name, default)


@app.route('/')
@admin_required
def index():
    return render_template('index.html')


@app.route('/inbox')
def inbox():
    return render_template('inbox.html')


@app.route('/dashboard')
@admin_required
def dashboard():
    return render_template('dashboard.html')


@app.route('/admin/login')
def admin_login_page():
    next_path = request.args.get('next', '/')
    return render_template('admin_login.html', next_path=next_path)


@app.route('/api/users')
def get_users():
    auth_error = require_admin_api()
    if auth_error:
        return auth_error

    try:
        return jsonify(load_users())
    except Exception as exc:
        return error_response(str(exc), 500)


@app.route('/api/admin/login', methods=['POST'])
def admin_login():
    data = request.get_json(silent=True) or {}
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''

    if not username or not password:
        return error_response("Usuario y contraseña obligatorios")

    if not hmac.compare_digest(username, app.config['ADMIN_USERNAME']) or not check_admin_password(password):
        log_audit_event(
            action='admin_login',
            actor_type='admin',
            actor_id=username or None,
            status='FAILURE',
            details={"reason": "invalid_credentials"},
        )
        return error_response("Credenciales de administrador inválidas", 401)

    session.permanent = True
    session['is_admin'] = True
    session['admin_username'] = username
    log_audit_event(action='admin_login', actor_type='admin', actor_id=username)
    return jsonify({"status": "success"})


@app.route('/api/admin/logout', methods=['POST'])
def admin_logout():
    admin_username = session.get('admin_username')
    log_audit_event(action='admin_logout', actor_type='admin', actor_id=admin_username)
    session.pop('is_admin', None)
    session.pop('admin_username', None)
    return jsonify({"status": "success"})


@app.route('/api/upload', methods=['POST'])
def upload_document():
    auth_error = require_admin_api()
    if auth_error:
        return auth_error

    if 'file' not in request.files:
        return error_response("No se ha recibido ningún archivo")

    file = request.files['file']
    users_json = request.form.get('users', '[]')
    try:
        users_data = json.loads(users_json)
    except json.JSONDecodeError:
        return error_response("Listado de firmantes no válido")

    if file.filename == '':
        return error_response("No se ha seleccionado ningún archivo")
    if not allowed_file(file.filename):
        return error_response("Solo se permiten archivos PDF")
    if not isinstance(users_data, list) or not users_data:
        return error_response("Selecciona al menos un firmante")

    # Las actas reconocibles requieren la revisión con Dirección incluida.
    data = file.read()
    file.seek(0)
    try:
        raw_title = pdf_text(data)
        if fp_actas.is_fp(raw_title):
            return error_response('Abre el acta de FP en Actas en lote para preparar sus casillas.', 409)
        title = normalize_acta(raw_title)
    except ValueError:
        title = ''
    if 'ACTA DE EVALUACION' in title and 'FIRMAS DEL PROFESORADO' in title:
        return error_response('Acta de Fenicia detectada. Ábrela en Actas en lote para revisar el grupo e incluir al director.', 409)
    allowed_users = get_allowed_user_map()
    unique_recipients = []
    seen_emails = set()

    for user in users_data:
        email = normalize_email(user.get('email'))
        if not email:
            return error_response("Hay firmantes sin correo válido")
        if email in seen_emails:
            continue
        catalog_user = allowed_users.get(email)
        if not catalog_user:
            return error_response(f"El firmante {email} no existe en el catálogo")
        unique_recipients.append(catalog_user)
        seen_emails.add(email)

    doc_id = str(uuid.uuid4())
    safe_name = sanitize_filename(file.filename)
    stored_filename = f"{doc_id}_{safe_name}"
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], stored_filename)
    file.save(file_path)

    notification_failures = []
    with get_db() as conn:
        conn.execute(
            'INSERT INTO documents (id, filename, total_signatures) VALUES (?, ?, ?)',
            (doc_id, safe_name, len(unique_recipients)),
        )

        for user in unique_recipients:
            sig_id = str(uuid.uuid4())
            conn.execute(
                '''
                INSERT INTO signatures (id, document_id, user_name, user_email, status)
                VALUES (?, ?, ?, ?, 'PENDING')
                ''',
                (sig_id, doc_id, user['nombre'], user['email']),
            )
            if not send_notification_email(user['email'], user['nombre'], safe_name):
                notification_failures.append(user['email'])

        conn.commit()

    log_audit_event(
        action='document_upload',
        actor_type='admin',
        actor_id=session.get('admin_username'),
        target_type='document',
        target_id=doc_id,
        details={
            "filename": safe_name,
            "recipient_count": len(unique_recipients),
            "notification_failures": notification_failures,
        },
    )

    response = {"status": "success", "doc_id": doc_id}
    if notification_failures:
        response["warning"] = (
            "Documento guardado, pero no se pudo enviar aviso a: "
            + ", ".join(notification_failures)
        )
    return jsonify(response)


@app.route('/api/request_login', methods=['POST'])
def request_login():
    data = request.get_json(silent=True) or {}
    email = normalize_email(data.get('email'))
    if not email:
        return error_response("Email required")

    allowed_users = get_allowed_user_map()
    if email not in allowed_users:
        log_audit_event(
            action='request_login_code',
            actor_type='signer',
            actor_id=email,
            status='FAILURE',
            details={"reason": "email_not_in_directory"},
        )
        return error_response("El correo no existe en el directorio de firmantes", 403)

    token = ''.join(str(secrets.randbelow(10)) for _ in range(6))
    expires_at = datetime.now() + timedelta(minutes=10)

    with get_db() as conn:
        conn.execute(
            'INSERT OR REPLACE INTO login_tokens (email, token, expires_at) VALUES (?, ?, ?)',
            (email, token, expires_at),
        )
        conn.commit()

    if send_login_code_email(email, token):
        log_audit_event(action='request_login_code', actor_type='signer', actor_id=email)
        return jsonify({"status": "success", "message": "Código enviado"})

    log_audit_event(
        action='request_login_code',
        actor_type='signer',
        actor_id=email,
        status='FAILURE',
        details={"reason": "email_delivery_failed"},
    )
    return error_response("Error enviando el correo", 500)


@app.route('/api/verify_login', methods=['POST'])
def verify_login():
    data = request.get_json(silent=True) or {}
    email = normalize_email(data.get('email'))
    token = (data.get('token') or '').strip()

    if email not in get_allowed_user_map():
        return error_response('Cuenta no activa', 403)
    if not email or not token:
        return error_response("Email y código son obligatorios")

    with get_db() as conn:
        row = conn.execute('SELECT token, expires_at FROM login_tokens WHERE email = ?', (email,)).fetchone()
        if not row:
            log_audit_event(
                action='verify_login_code',
                actor_type='signer',
                actor_id=email,
                status='FAILURE',
                details={"reason": "token_missing"},
            )
            return error_response("No token found", 401)

        if datetime.now() > datetime.fromisoformat(row['expires_at']):
            conn.execute('DELETE FROM login_tokens WHERE email = ?', (email,))
            conn.commit()
            log_audit_event(
                action='verify_login_code',
                actor_type='signer',
                actor_id=email,
                status='FAILURE',
                details={"reason": "token_expired"},
            )
            return jsonify({"error": "Token expired"}), 401

        if row['token'] != token:
            log_audit_event(
                action='verify_login_code',
                actor_type='signer',
                actor_id=email,
                status='FAILURE',
                details={"reason": "token_invalid"},
            )
            return error_response("Invalid token", 401)

        conn.execute('DELETE FROM login_tokens WHERE email = ?', (email,))
        conn.commit()

    session.permanent = True
    session['user_email'] = email
    log_audit_event(action='verify_login_code', actor_type='signer', actor_id=email)
    return jsonify({"status": "success"})


@app.route('/api/logout', methods=['POST'])
def logout():
    user_email = session.get('user_email')
    if user_email:
        log_audit_event(action='signer_logout', actor_type='signer', actor_id=user_email)
    session.clear()
    return jsonify({"status": "success"})


@app.route('/api/pending/<email>')
def get_pending_signatures(email):
    normalized_email = normalize_email(email)
    if session.get('user_email') != normalized_email:
        return error_response("Unauthorized", 401)

    rows = fetch_all(
        '''
        SELECT s.id as sig_id, d.id as doc_id, d.filename, d.upload_date, s.status,
               d.current_signed_filename, d.current_revision
        FROM signatures s
        JOIN documents d ON s.document_id = d.id
        WHERE s.user_email = ? AND s.status = 'PENDING'
        ORDER BY d.upload_date DESC
        ''',
        (normalized_email,),
    )
    items = []
    for row in rows:
        item = dict(row)
        item['preview_url'] = build_current_document_url(item)
        items.append(item)
    return jsonify(items)


@app.route('/api/dashboard')
def get_dashboard_stats():
    auth_error = require_admin_api()
    if auth_error:
        return auth_error

    rows = fetch_all(
        '''
        SELECT d.id, d.filename, d.upload_date, d.total_signatures, d.current_signed_filename, d.current_revision,
               (SELECT COUNT(*) FROM signatures WHERE document_id = d.id AND status = 'SIGNED') as signed_count
        FROM documents d
        ORDER BY d.upload_date DESC
        '''
    )
    docs = {row['id']: dict(row, signatures=[]) for row in rows}
    for sig in fetch_all('SELECT document_id,user_name,user_email,status,signature_date FROM signatures ORDER BY user_name = ?, user_name', (DIRECTOR_NAME,)):
        if sig['document_id'] in docs:
            docs[sig['document_id']]['signatures'].append(dict(sig, director=sig['user_name']==DIRECTOR_NAME))
    return jsonify(list(docs.values()))


@app.route('/api/sign/<sig_id>', methods=['POST'])
def sign_document_api(sig_id):
    sig, auth_error = get_signature_for_session(sig_id)
    if auth_error:
        return auth_error

    with get_db() as conn:
        conn.execute(
            '''
            UPDATE signatures
            SET status = 'SIGNED', signature_date = ?
            WHERE id = ?
            ''',
            (datetime.now(), sig['id']),
        )
        conn.commit()

    log_audit_event(
        action='sign_document_compat',
        actor_type='signer',
        actor_id=sig['user_email'],
        target_type='signature',
        target_id=sig['id'],
    )
    return jsonify({"status": "success"})


@app.route('/api/prepare_signature/<sig_id>')
def prepare_signature(sig_id):
    sig, auth_error = get_signature_for_session(sig_id)
    if auth_error:
        return auth_error
    if sig['status'] != 'PENDING':
        return error_response("Esta firma ya no está pendiente", 409)

    doc = fetch_one('SELECT * FROM documents WHERE id = ?', (sig['document_id'],))
    if not doc:
        return error_response("Document not found", 404)

    file_path = build_current_document_path(doc)
    if not os.path.exists(file_path):
        return error_response("File not found", 404)

    with open(file_path, 'rb') as file_obj:
        pdf_b64 = base64.b64encode(file_obj.read()).decode('utf-8')

    slot = None
    acta = fetch_one('SELECT grupo FROM actas_sent WHERE doc_id=?', (doc['id'],))
    if acta:
        with open(build_original_document_path(doc), 'rb') as original:
            data = original.read()
        boxes = fenicia_slots.positions(data)
        group, rules = fenicia_slots.exceptions_for(pdf_text(data), boxes)
        email = normalize_email(sig['user_email'])
        if group == acta['grupo'] and email in rules:
            slot, _ = rules[email]
            if slot is None and fenicia_slots.PHYSICAL_EDUCATION and email == fenicia_slots.PHYSICAL_EDUCATION['correo']:
                # PAdES without page, coordinates or image leaves the form untouched.
                extra_params = 'signingReason=Firma de acta de Educacion Fisica en Portafirmas Queipo\n'
            else:
                extra_params = fenicia_slots.params(slot)
        else:
            slot = fenicia_slots.slot_for(boxes, sig['user_name'], sig['user_name']==DIRECTOR_NAME)
            if not slot:
                return error_response('No se ha identificado una casilla segura para tu nombre. Revisa el acta con Dirección.', 409)
            extra_params = fenicia_slots.params(slot)
    else:
        fecha_corta = datetime.now().strftime('%d/%m/%Y %H:%M')
        inbox_url = f"{app.config['PUBLIC_BASE_URL']}/inbox"
        visible_signature_text = (
            "FIRMADO\n"
            "ELECTRONICAMENTE\n"
            f"{sig['user_name']}\n"
            f"{fecha_corta}\n"
            "PORTAFIRMAS QUEIPO"
        )
        extra_params = (
            "signaturePage=1\n"
            "signingReason=Documento firmado en Portafirmas Queipo\n"
            "signaturePositionOnPageLowerLeftX=18\n"
            "signaturePositionOnPageLowerLeftY=20\n"
            "signaturePositionOnPageUpperRightX=118\n"
            "signaturePositionOnPageUpperRightY=156\n"
            "layer2FontFamily=1\n"
            "layer2FontSize=7\n"
            "layer2FontColor=#B71C1C\n"
            "layer2FontStyle=1\n"
            f"layer2Text={visible_signature_text}\n"
            f"layer4Text=Verificacion y acceso: {inbox_url}\n"
        )

    return jsonify({
        "status": "success",
        "pdf_base64": pdf_b64,
        "extra_params": extra_params,
        "stamp": {"signer":slot.get("signer"), "director":slot["director"], "page":slot["page"], "height":slot["h"],
                  "when":datetime.now().strftime("%d/%m/%y  ·  %H:%M")} if slot else None,
        "base_revision": doc['current_revision'] or 0,
    })


@app.route('/api/save_signed/<sig_id>', methods=['POST'])
def save_signed(sig_id):
    sig, auth_error = get_signature_for_session(sig_id)
    if auth_error:
        return auth_error
    if sig['status'] == 'SIGNED':
        return error_response("El documento ya estaba firmado", 409)

    data = request.get_json(silent=True) or {}
    signed_b64 = data.get('signed_b64')
    base_revision = data.get('base_revision')
    if not signed_b64:
        return error_response("No signature data")
    if base_revision is None:
        return error_response("No signature revision provided")

    doc = fetch_one('SELECT * FROM documents WHERE id = ?', (sig['document_id'],))
    if not doc:
        return error_response("Document not found", 404)
    current_revision = doc['current_revision'] or 0
    try:
        base_revision = int(base_revision)
    except (TypeError, ValueError):
        return error_response("Invalid signature revision")
    if base_revision != current_revision:
        log_audit_event(
            action='sign_document',
            actor_type='signer',
            actor_id=sig['user_email'],
            target_type='signature',
            target_id=sig_id,
            status='FAILURE',
            details={
                "document_id": sig['document_id'],
                "reason": "stale_revision",
                "expected_revision": current_revision,
                "received_revision": base_revision,
            },
        )
        return error_response(
            "El documento ha cambiado porque otro profesor ya ha firmado. Vuelve a abrirlo y firma la versión actual.",
            409,
        )

    try:
        signed_bytes = base64.b64decode(signed_b64, validate=True)
    except Exception:
        return error_response("La firma recibida no es válida")

    if not signed_bytes.startswith(b'%PDF'):
        return error_response("El contenido firmado no es un PDF válido")

    next_revision = current_revision + 1
    aggregate_filename = f"{doc['id']}_rev_{next_revision}_SIGNED_{doc['filename']}"
    file_path = os.path.join(app.config['SIGNED_FOLDER'], aggregate_filename)
    with open(file_path, 'wb') as file_obj:
        file_obj.write(signed_bytes)

    with get_db() as conn:
        refreshed_doc = conn.execute(
            'SELECT current_revision FROM documents WHERE id = ?',
            (sig['document_id'],),
        ).fetchone()
        latest_revision = refreshed_doc['current_revision'] or 0
        if latest_revision != current_revision:
            conn.rollback()
            if os.path.exists(file_path):
                os.remove(file_path)
            log_audit_event(
                action='sign_document',
                actor_type='signer',
                actor_id=sig['user_email'],
                target_type='signature',
                target_id=sig_id,
                status='FAILURE',
                details={
                    "document_id": sig['document_id'],
                    "reason": "race_condition",
                    "expected_revision": current_revision,
                    "received_revision": latest_revision,
                },
            )
            return error_response(
                "El documento ha cambiado mientras se guardaba la firma. Vuelve a abrirlo y firma la versión actual.",
                409,
            )
        conn.execute(
            '''
            UPDATE signatures
            SET status = 'SIGNED', signature_date = ?
            WHERE id = ?
            ''',
            (datetime.now(), sig_id),
        )
        conn.execute(
            '''
            UPDATE documents
            SET current_signed_filename = ?, current_revision = ?
            WHERE id = ?
            ''',
            (aggregate_filename, next_revision, sig['document_id']),
        )
        conn.commit()

    log_audit_event(
        action='sign_document',
        actor_type='signer',
        actor_id=sig['user_email'],
        target_type='signature',
        target_id=sig_id,
        details={"document_id": sig['document_id'], "revision": next_revision},
    )
    return jsonify(status="success", signed_url="/signed/"+aggregate_filename)


@app.route('/storage', methods=['GET', 'POST'])
@app.route('/retriever', methods=['GET', 'POST'])
def dummy_servlets():
    operation = get_request_param('op')
    item_id = get_request_param('id')

    if operation == 'put':
        payload = get_request_param('dat')
        if not item_id or not payload:
            return ("err-01:=Missing parameters", 400, {'Content-Type': 'text/plain; charset=utf-8'})
        with get_db() as conn:
            conn.execute(
                '''
                INSERT OR REPLACE INTO intermediate_store (id, payload, created_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ''',
                (item_id, payload),
            )
            conn.commit()
        return ("OK", 200, {'Content-Type': 'text/plain; charset=utf-8'})

    if operation == 'get':
        if not item_id:
            return ("err-01:=Missing id", 400, {'Content-Type': 'text/plain; charset=utf-8'})
        row = fetch_one('SELECT payload FROM intermediate_store WHERE id = ?', (item_id,))
        if not row:
            return ("err-06:=No data", 200, {'Content-Type': 'text/plain; charset=utf-8'})
        return (row['payload'], 200, {'Content-Type': 'text/plain; charset=utf-8'})

    return ("OK", 200, {'Content-Type': 'text/plain; charset=utf-8'})


@app.route('/api/delete_doc/<doc_id>', methods=['DELETE'])
def delete_document(doc_id):
    auth_error = require_admin_api()
    if auth_error:
        return auth_error

    with get_db() as conn:
        doc = conn.execute('SELECT filename FROM documents WHERE id = ?', (doc_id,)).fetchone()
        if not doc:
            return error_response("Document not found", 404)

        sigs = conn.execute('SELECT id FROM signatures WHERE document_id = ?', (doc_id,)).fetchall()

        orig_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{doc_id}_{doc['filename']}")
        if os.path.exists(orig_path):
            os.remove(orig_path)

        for sig in sigs:
            signed_filename = f"{sig['id']}_SIGNED_{doc['filename']}"
            signed_path = os.path.join(app.config['SIGNED_FOLDER'], signed_filename)
            if os.path.exists(signed_path):
                os.remove(signed_path)

        conn.execute('DELETE FROM signatures WHERE document_id = ?', (doc_id,))
        conn.execute('DELETE FROM documents WHERE id = ?', (doc_id,))
        conn.commit()

    log_audit_event(
        action='delete_document',
        actor_type='admin',
        actor_id=session.get('admin_username'),
        target_type='document',
        target_id=doc_id,
        details={"filename": doc['filename'], "signature_count": len(sigs)},
    )
    return jsonify({"status": "success"})


@app.route('/api/doc_status/<doc_id>')
def get_doc_status(doc_id):
    auth_error = require_admin_api()
    if auth_error:
        return auth_error

    rows = fetch_all(
        '''
        SELECT id as sig_id, user_name, user_email, status, signature_date
        FROM signatures
        WHERE document_id = ? ORDER BY user_name = ?, user_name
        ''',
        (doc_id, DIRECTOR_NAME),
    )
    return jsonify([dict(row) for row in rows])


@app.route('/api/audit')
def get_audit_log():
    auth_error = require_admin_api()
    if auth_error:
        return auth_error

    filters = []
    params = []

    actor_type = (request.args.get('actor_type') or '').strip()
    actor_id = (request.args.get('actor_id') or '').strip()
    action = (request.args.get('action') or '').strip()
    status = (request.args.get('status') or '').strip()
    date_from = (request.args.get('date_from') or '').strip()
    date_to = (request.args.get('date_to') or '').strip()
    limit = parse_positive_int(request.args.get('limit'), 100, maximum=300)

    if actor_type:
        filters.append('actor_type = ?')
        params.append(actor_type)
    if actor_id:
        filters.append('LOWER(COALESCE(actor_id, "")) LIKE ?')
        params.append(f"%{actor_id.lower()}%")
    if action:
        filters.append('action = ?')
        params.append(action)
    if status:
        filters.append('status = ?')
        params.append(status)
    if date_from:
        filters.append('DATE(created_at) >= DATE(?)')
        params.append(date_from)
    if date_to:
        filters.append('DATE(created_at) <= DATE(?)')
        params.append(date_to)

    where_clause = ''
    if filters:
        where_clause = 'WHERE ' + ' AND '.join(filters)

    rows = fetch_all(
        f'''
        SELECT id, created_at, actor_type, actor_id, action, target_type, target_id, status, ip_address, user_agent, details_json
        FROM audit_logs
        {where_clause}
        ORDER BY id DESC
        LIMIT ?
        ''',
        (*params, limit),
    )

    results = []
    for row in rows:
        item = dict(row)
        try:
            item['details'] = json.loads(item.pop('details_json') or '{}')
        except json.JSONDecodeError:
            item['details'] = {}
            item.pop('details_json', None)
        results.append(item)

    return jsonify(results)


@app.route('/uploads/<path:filename>')
def download_file(filename):
    if not can_access_uploaded_file(filename):
        return error_response("Unauthorized", 401)
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


@app.route('/signed/<path:filename>')
def download_signed_file(filename):
    if not can_access_signed_file(filename):
        return error_response("Unauthorized", 401)
    return send_from_directory(app.config['SIGNED_FOLDER'], filename)


if __name__ == '__main__':
    app.run(debug=True, host=app.config['HOST'], port=app.config['PORT'])
