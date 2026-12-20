"""Revisión de actas y borrador privado sin solicitudes de firma."""
import hashlib
import fp_actas
from fenicia_slots import DIRECTOR_NAME
from tempfile import SpooledTemporaryFile
from zipfile import ZipFile
from flask import Response, send_file
import json
import os
import re
import shutil
import subprocess
import unicodedata
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import Blueprint, current_app, jsonify, render_template, request, session

from db import get_db, log_audit_event
from mail_service import send_email
from security import admin_required, error_response, require_admin_api, sanitize_filename
from user_directory import directory_rows, load_users

actas = Blueprint('actas', __name__)
MB = 1024 * 1024


def normalize(text):
    text = text.upper().replace('º', ' ').replace('ª', ' ').replace('°', ' ')
    text = unicodedata.normalize('NFD', text).encode('ascii', 'ignore').decode()
    return re.sub('[^A-Z0-9]+', ' ', text).strip()


def detect(text, groups):
    # Prioritize the explicit group field over truncated subject codes (E#2F).
    header = re.findall(r'(?im)\b(?:grupo|unidad)\s*:\s*([a-z0-9]+_[a-z0-9]+)\b', text)
    if header:
        return {g for g in groups if g.upper() in {x.upper() for x in header}}
    value = normalize(re.sub(r'\b[A-Z]+#\w+', ' ', text))
    found = set()
    for group in groups:
        code = normalize(group)
        parts = re.findall('[A-Z]+|[0-9]+', code)
        patterns = [' *'.join(parts)]
        if len(parts) == 3 and parts[0] in ('E', 'B', 'BD'):
            prefix, grade, letter = parts
            level = {'E': 'E *S *O', 'B': 'BACH(?:ILLERATO)?', 'BD': 'BACH(?:ILLERATO)? DISTANCIA'}[prefix]
            patterns.extend([f'{grade} *(?:DE +)?{level} *(?:GRUPO +|UNIDAD +)?{letter}',
                             f'{level} *{grade} *{letter}', f'{grade} *{letter} +{level}'])
        if any(re.search(r'(?<![A-Z0-9])'+pat+r'(?![A-Z0-9])', value) for pat in patterns):
            found.add(group)
    return found




def director_email(users):
    matches = [u['email'] for u in users if u['nombre'] == DIRECTOR_NAME]
    return matches[0] if len(matches) == 1 else None


def catalog():
    users = load_users()
    groups = sorted({g for u in users for g in u['groups']})
    version = hashlib.sha256(json.dumps(users, sort_keys=True).encode()).hexdigest()
    return users, groups, version


DRAFT = Path(__file__).with_name('borrador-actas')


def draft_index():
    path = DRAFT / 'index.json'
    return json.loads(path.read_text(encoding='utf8')) if path.is_file() else None


def draft_pdf(item):
    digest = item['sha']
    if not re.fullmatch('[a-f0-9]{64}', digest):
        raise ValueError('Referencia de borrador incorrecta.')
    data = (DRAFT / (digest + '.pdf')).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('Ha cambiado el PDF del borrador. Revisa las casillas.')
    return data


@actas.get('/api/actas/borrador/<int:index>')
def draft_file(index):
    error = require_admin_api()
    if error:
        return error
    draft = draft_index()
    if not draft or index >= len(draft['files']):
        return error_response('Acta no disponible.', 404)
    try:
        data = draft_pdf(draft['files'][index])
    except (OSError, ValueError):
        return error_response('Revisa el PDF del borrador.', 409)
    return Response(data, mimetype='application/pdf', headers={'Cache-Control': 'private, no-store'})


def read_pdf(file):
    if not file or not file.filename.lower().endswith('.pdf'):
        raise ValueError('Selecciona un archivo PDF.')
    data = file.read(16 * MB + 1)
    if len(data) > 16 * MB:
        raise ValueError('El PDF supera los 16 MB.')
    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:
        raise ValueError('El archivo no parece un PDF completo.')
    data = fp_actas.original(data)
    digest = hashlib.sha256(data).hexdigest()
    # Solo copias revisadas del mismo original. FP reconstruye su cuadrícula aparte.
    draft = draft_index()
    if draft:
        for item in draft['files']:
            if digest in (item['source'], item['sha']):
                if draft['version'] != catalog()[2]:
                    raise ValueError('El profesorado ha cambiado. Revisa el borrador.')
                if digest == item['source'] and digest != item['sha']:
                    data = fp_actas.original(draft_pdf(item))
                break
    return data, hashlib.sha256(data).hexdigest()


def pdf_text(data):
    tool = shutil.which('pdftotext') or '/opt/homebrew/bin/pdftotext'
    try:
        proc = subprocess.run([tool, '-layout', '-enc', 'UTF-8', '-', '-'], input=data,
                              capture_output=True, timeout=12)
    except (OSError, subprocess.TimeoutExpired):
        return ''
    if proc.returncode:
        raise ValueError('PDF protegido o ilegible. Comprueba el archivo.')
    return proc.stdout.decode('utf8', errors='replace')


def compare_roster(data, users, full_directory, text=None):
    """Match only names from signature cells. Never use the student roster."""
    from fenicia_slots import positions, tokens, exceptions_for
    matches, extra, repeated = set(), [], set()
    index = defaultdict(list)
    for u in full_directory.values():
        index[tuple(tokens(u['nombre']))].append(u)
    active = {u['email']:u['nombre'] for u in users}
    boxes = positions(data)
    group, rules = exceptions_for(text if text is not None else pdf_text(data), boxes)
    notes = {email: note for email, (_, note) in rules.items() if email in active}
    matches.update(notes)
    assigned = {tuple(slot['name']) for email, (slot, _) in rules.items() if slot and email in notes}
    for box in boxes:
        key = tuple(box['name'])
        if key in repeated or key in assigned:
            continue
        repeated.add(key)
        candidates = index.get(key, [])
        if len(candidates)!=1:
            extra.append(box['label'] + (' · nombre ambiguo' if candidates else ' · revisar nombre'))
            continue
        user = candidates[0]
        if user['email'] in active:
            matches.add(user['email'])
        else:
            sub = active.get(user.get('cover'))
            extra.append(user['nombre'] + (' · sustituye ' + sub if sub else ' · de baja'))
    return dict(emails=sorted(matches), extra=extra, notes=notes, group=group,
                teaching=any(not (b['director'] or b['tutor']) for b in boxes),
                named=bool(boxes))


@actas.get('/actas')
@admin_required
def page():
    trial = private_trial()
    return render_template('actas.html', draft=draft_index(), enabled=current_app.config['SEND_ENABLED'], trial_owner=trial['owner'] if trial else None)


@actas.route('/api/actas', methods=['GET', 'POST'])
def review():
    error = require_admin_api()
    if error:
        return error
    users, groups, version = catalog()
    director = director_email(users)
    if not director:
        return error_response('No se pudo identificar al director activo. Revisa Profesorado.', 409)
    if request.method == 'GET':
        return jsonify(director=director, users=users, groups=groups, version=version, local=current_app.config['PUBLIC_BASE_URL'].startswith(('http://127.', 'http://localhost')))
    file = request.files.get('file')
    try:
        data, digest = read_pdf(file)
        text = pdf_text(data)
        fp = fp_actas.plan(text, users, director)
    except ValueError as exc:
        return error_response(str(exc))
    by_name = detect(file.filename[:-4], groups)
    by_text = detect(text, groups)
    with get_db() as db:
        if already_sent(db, digest):
            return error_response('Este PDF ya está en Seguimiento.', 409)
        full_directory = directory_rows(db)
    if fp:
        return jsonify(comparison=dict(group=fp['group'], fp=fp), digest=digest,
                       filename=sorted(by_name), content=[fp['group']], readable=True, pendientes=False)
    return jsonify(comparison=compare_roster(data,users,full_directory,text),digest=digest, filename=sorted(by_name), content=sorted(by_text),
                   readable=bool(text.strip()),
                   pendientes=bool(re.search(r'EVALUACION DE (?:MATERIAS )?PENDIENTES', normalize(text))))


@actas.post('/api/actas/fp')
def fp_preview():
    error = require_admin_api()
    if error:
        return error
    users, _, version = catalog()
    if request.form.get('version') != version:
        return error_response('Recarga el directorio antes de generar la copia.', 409)
    try:
        data, digest = read_pdf(request.files.get('file'))
        plan = fp_actas.plan(pdf_text(data), users, director_email(users))
        if not plan or plan['group']!=request.form.get('group') or digest!=request.form.get('digest'):
            raise ValueError('Comprueba el grupo y el PDF de FP.')
        prepared = fp_actas.prepare(data, plan, users, request.form.getlist('email'))
        return Response(prepared, mimetype='application/pdf', headers={
            'Cache-Control':'private, no-store',
            'Content-Disposition':f"inline; filename={plan['group']}_FP.pdf"})
    except ValueError as exc:
        return error_response(str(exc))


def already_sent(db, digest):
    return db.execute('SELECT 1 FROM actas_sent a JOIN documents d ON a.doc_id=d.id WHERE digest=?',
                      (digest,)).fetchone()


def notify(item):
    email, groups = item
    url = os.environ.get('PUBLIC_BASE_URL', 'http://127.0.0.1:5002').rstrip('/')
    try:
        return send_email(email, 'Actas pendientes de firma · Portafirmas Queipo',
                          f'Tienes {len(groups)} acta(s) pendientes de firma.\n'
                          f'Grupos: {", ".join(sorted(set(groups)))}\n\nRevisa tu bandeja: {url}/inbox')
    except Exception:
        return False


@actas.post('/api/actas/enviar')
def send():
    error = require_admin_api()
    if error:
        return error
    files = request.files.getlist('file')
    try:
        items = json.loads(request.form.get('items', ''))
    except ValueError:
        return error_response('No se pudo leer el lote.')
    if not isinstance(items, list) or not files or len(files) != len(items):
        return error_response('Lote incompleto.')
    paths, seen, notifications = [], set(), defaultdict(list)
    batch = uuid.uuid4().hex
    try:
        with get_db() as db:
            db.execute('BEGIN IMMEDIATE')
            users, groups, version = catalog()
            if request.form.get('version') != version:
                raise ValueError('El directorio ha cambiado. Recarga y revisa de nuevo las actas.')
            director = director_email(users)
            if not director:
                raise ValueError('Revisa la ficha del director antes de enviar.')
            people = {u['email']: u['nombre'] for u in users}
            for file, item in zip(files, items):
                if not isinstance(item, dict) or item.get('reviewed') is not True:
                    raise ValueError('Todas las actas necesitan revisión.')
                group, emails = item.get('group'), item.get('emails')
                if group not in groups or not isinstance(emails, list) or not emails or any(
                        not isinstance(e, str) or e not in people for e in emails):
                    raise ValueError('Revisa el grupo y los firmantes activos.')
                data, digest = read_pdf(file)
                if digest != item.get('digest') or digest in seen or already_sent(db, digest):
                    raise ValueError('PDF modificado o repetido. Comprueba Seguimiento antes de volver a enviar.')
                plan = fp_actas.plan(pdf_text(data), users, director)
                if plan:
                    if plan['group']!=group or not item.get('fpVersion')==fp_actas.version():
                        raise ValueError('El grupo o los módulos de FP han cambiado. Revisa el acta.')
                    data = fp_actas.prepare(data, plan, users, emails)
                seen.add(digest)
                doc = str(uuid.uuid4())
                filename = group.replace(' ', '_')+'_'+sanitize_filename(file.filename)[:80]
                if not filename.lower().endswith('.pdf'):
                    filename += '.pdf'
                path = Path(current_app.config['UPLOAD_FOLDER']) / (doc+'_'+filename)
                with path.open('xb') as out:
                    paths.append(path)
                    out.write(data)
                emails = sorted(set(emails) - {director}, key=people.get) + [director]
                db.execute('INSERT INTO documents (id,filename,total_signatures) VALUES (?,?,?)',
                           (doc,filename,len(emails)))
                db.execute('INSERT INTO actas_sent VALUES (?,?,?,?)',(doc,digest,batch,group))
                for email in emails:
                    db.execute('INSERT INTO signatures (id,document_id,user_name,user_email) VALUES (?,?,?,?)',
                               (str(uuid.uuid4()),doc,people[email],email))
                    notifications[email].append(group)
                db.execute("""INSERT INTO audit_logs(actor_type,actor_id,action,target_type,target_id,details_json)
                              VALUES ('admin',?,'document_upload','document',?,?)""",
                           (session.get('admin_username'),doc,json.dumps(dict(lote=batch,grupo=group,
                              filename=filename,recipient_count=len(emails)))))
    except Exception as exc:
        for path in paths:
            path.unlink(missing_ok=True)
        if isinstance(exc, ValueError):
            return error_response(str(exc))
        raise
    with ThreadPoolExecutor(max_workers=3) as pool:
        failures = [email for email, ok in zip(notifications, pool.map(notify, notifications.items())) if not ok]
    log_audit_event('actas_enviadas','admin',session.get('admin_username'),'lote',batch,
                    details={'actas':len(files),'avisos_fallidos':failures})
    return jsonify(count=len(files), people=len(notifications), failures=failures)


def private_trial():
    """Only the configured director can request this exact, prechecked PDF set."""
    path = Path(__file__).with_name('directorio-prueba.json')
    if current_app.config['SEND_ENABLED'] or draft_index() or not path.is_file():
        return None
    trial = json.loads(path.read_text(encoding='utf8'))
    if (session.get('admin_username') == trial['owner'] == director_email(load_users())
            and len(trial['files']) == 66):
        return trial
    return None


@actas.post('/api/actas/prueba-direccion')
def trial_send():
    error = require_admin_api()
    if error:
        return error
    trial = private_trial()
    if not trial:
        return error_response('Prueba no disponible para esta cuenta.', 403)
    owner = trial['owner']
    expected = trial['files']
    files = request.files.getlist('file')
    if (set(request.files) != {'file'} or len(files) != len(expected)
            or request.form.to_dict(flat=False) != {'confirm': [owner]}):
        return error_response('Revisa el lote y la cuenta de Dirección.')
    items = {}
    for file in files:
        data = file.read(16 * MB + 1)
        digest = hashlib.sha256(data).hexdigest()
        if digest in items or digest not in expected or file.filename != expected[digest][0]:
            return error_response('Selecciona solo las 66 actas individuales de la carpeta «Por grupo».')
        items[digest] = data
    batch = 'prueba-' + uuid.uuid4().hex
    paths = []
    try:
        with get_db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("""SELECT 1 FROM actas_sent a JOIN documents d ON a.doc_id=d.id
                             WHERE a.batch LIKE 'prueba-%' LIMIT 1""").fetchone():
                return error_response('La prueba ya se creó. Comprueba tu bandeja.', 409)
            for digest, (name, group) in expected.items():
                doc = 'prueba-' + str(uuid.uuid4())
                filename = 'PRUEBA_' + sanitize_filename(name)
                path = Path(current_app.config['UPLOAD_FOLDER']) / (doc + '_' + filename)
                with path.open('xb') as out:
                    paths.append(path)
                    out.write(items[digest])
                db.execute('INSERT INTO documents (id,filename,total_signatures) VALUES (?,?,1)', (doc,filename))
                db.execute('INSERT INTO actas_sent VALUES (?,?,?,?)', (doc,'prueba:'+digest,batch,group))
                db.execute('INSERT INTO signatures (id,document_id,user_name,user_email) VALUES (?,?,?,?)',
                           (str(uuid.uuid4()),doc,DIRECTOR_NAME,owner))
            db.execute("""INSERT INTO audit_logs(actor_type,actor_id,action,target_type,target_id,details_json)
                          VALUES ('admin',?,'prueba_direccion','lote',?,?)""",
                       (owner,batch,json.dumps({'actas':len(items),'recipient_count':1})))
    except Exception:
        for path in paths:
            path.unlink(missing_ok=True)
        raise
    url = current_app.config['PUBLIC_BASE_URL'] + '/inbox'
    try:
        sent = send_email(owner, 'Prueba privada de Dirección · 66 actas',
                          f'Las 66 actas de prueba están en tu bandeja. Solo tú puedes firmarlas.\n{url}')
    except Exception:
        sent = False
    return jsonify(count=len(items), notified=bool(sent))


def completed_minutes():
    """Only final aggregate revisions, never drafts or individual signatures."""
    owner = session.get('admin_username') == director_email(load_users())
    result = {'oficiales': []}
    if owner:
        result['pruebas'] = []
    with get_db() as db:
        rows = db.execute("""
            SELECT d.id,d.filename,d.current_signed_filename,d.current_revision,a.batch,a.grupo
            FROM actas_sent a JOIN documents d ON d.id=a.doc_id
            JOIN signatures s ON s.document_id=d.id
            WHERE d.total_signatures>0 AND d.current_revision=d.total_signatures
              AND d.current_signed_filename IS NOT NULL
            GROUP BY d.id
            HAVING COUNT(*)=d.total_signatures
               AND SUM(CASE WHEN s.status='SIGNED' THEN 1 ELSE 0 END)=d.total_signatures
            ORDER BY a.grupo,d.upload_date,d.id
        """)
        for row in rows:
            private = row['batch'].startswith('prueba-') or row['id'].startswith('prueba-')
            if not private or owner:
                result['pruebas' if private else 'oficiales'].append(row)
    return result


def archive_name(group, text, trial, used):
    group = re.sub(r'[^A-Za-z0-9_-]+', '_', group).strip('_')
    title = normalize(text)
    year = re.search(r'\b(?:CURSO(?: ACADEMICO)?|ANO ACADEMICO) (20\d\d) (20\d\d)\b', title)
    period = re.search(r'\b([123]) EVALUACION\b', title)
    if period:
        label = period[1] + 'a_evaluacion'
    elif 'EXTRAORDINARIA' in title:
        label = 'extraordinaria'
    elif 'ORDINARIA' in title:
        label = 'ordinaria'
    elif 'EVALUACION FINAL' in title:
        label = 'evaluacion_final'
    else:
        label = 'evaluacion_sin_identificar'
    if year:
        label += '_' + year[1] + '-' + year[2]
    base = ('PRUEBA_' if trial else '') + (group or 'grupo') + '_' + label
    name = base + '.pdf'
    number = 1
    while name.casefold() in used:
        number += 1
        name = f'{base}_{number}.pdf'
    used.add(name.casefold())
    return name


@actas.get('/api/actas/terminadas')
def finished_counts():
    error = require_admin_api()
    if error:
        return error
    return jsonify({key: len(rows) for key, rows in completed_minutes().items()})


@actas.get('/api/actas/terminadas/<kind>.zip')
def finished_zip(kind):
    error = require_admin_api()
    if error:
        return error
    rows = completed_minutes().get(kind)
    if not rows:
        return error_response('No hay actas terminadas disponibles.', 404)
    folder = Path(current_app.config['SIGNED_FOLDER']).resolve()
    stream = SpooledTemporaryFile(max_size=8 * MB)
    used = set()
    try:
        with ZipFile(stream, 'w') as archive:
            for row in rows:
                filename = row['current_signed_filename']
                prefix = f"{row['id']}_rev_{row['current_revision']}_SIGNED_"
                path = folder / filename
                if (not filename.startswith(prefix) or path.parent != folder
                        or path.is_symlink() or not path.is_file()):
                    raise ValueError('Revisión no disponible')
                data = path.read_bytes()
                if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:
                    raise ValueError('PDF incompleto')
                group = row['grupo']
                modality = re.search(r'_(Ciencias|Humanidades)\.pdf$', row['filename'], re.I)
                if modality:
                    group += '_' + modality[1].title()
                name = archive_name(group, pdf_text(data), kind == 'pruebas', used)
                archive.writestr(name, data)
        stream.seek(0)
        return send_file(stream, mimetype='application/zip', as_attachment=True,
                         download_name=f'Actas-{kind}-terminadas.zip')
    except (ValueError, OSError, subprocess.TimeoutExpired):
        stream.close()
        return error_response('No se pudo preparar el ZIP completo. Revisa los PDF firmados.', 409)
