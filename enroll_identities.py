"""Preparar el fichero privado con la relación oficial y los correos confirmados."""
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import secrets
from tempfile import NamedTemporaryFile

from openpyxl import load_workbook
from signer_identity import STORE, binding, document_id, IdentityError


def build(accounts, rows, overrides, key):
    names, emails, holders = defaultdict(set), defaultdict(set), defaultdict(set)
    for name, value, email in rows:
        try:
            identifier = document_id(value)
        except IdentityError:
            continue
        name = str(name).strip()
        address = str(overrides.get(name, email)).strip().lower()
        names[name].add(identifier)
        emails[address].add(identifier)
        holders[identifier].add(name)
    counts = Counter(user['nombre'] for user in accounts)
    result, missing = {}, []
    for user in accounts:
        name, email = user['nombre'], user['email']
        ids = names[name]
        if (counts[name] != 1 or len(ids) != 1 or ids != emails[email]
                or len(holders[next(iter(ids))]) != 1):
            missing.append(email)
            continue
        handle, proof = binding(key, user, next(iter(ids)))
        if handle in result:
            raise ValueError('Cuenta duplicada.')
        result[handle] = proof
    return result, missing


def enroll(accounts, filename, overrides, directory, expected):
    os.umask(0o077)
    book = load_workbook(filename, read_only=True, data_only=True)
    sheet = book['PERSONAL DEL CENTRO']
    rows = sheet.values
    for _ in range(4):
        next(rows)
    header = list(next(rows))
    indexes = [header.index(col) for col in ('Empleado/a', 'DNI/Pasaporte', 'Correo electrónico')]
    source = ([row[i] for i in indexes] for row in rows if row[indexes[0]])
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    keyfile = directory / 'identity.key'
    key = keyfile.read_bytes() if keyfile.exists() else secrets.token_bytes(32)
    if len(key) != 32:
        raise ValueError('Clave de identidad no válida.')
    result, missing = build(accounts, source, overrides, key)
    book.close()
    print('Vinculadas:', len(result), 'Pendientes:', len(missing))
    if len(result) != expected:
        raise ValueError('Revisa el directorio y las coincidencias antes de sustituir los vínculos.')
    if not keyfile.exists():
        with keyfile.open('xb') as f:
            f.write(key)
    with NamedTemporaryFile(mode='w', dir=directory, delete=False) as f:
        json.dump(result, f)
    os.replace(f.name, directory / 'identity.json')
    return missing


if __name__ == '__main__':
    import argparse
    from flask import Flask
    from settings import apply_app_config
    from user_directory import load_users
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('listado', type=Path)
    cli.add_argument('--correos-confirmados', type=Path)
    cli.add_argument('--esperados', type=int, required=True)
    args = cli.parse_args()
    overrides = json.loads(args.correos_confirmados.read_text()) if args.correos_confirmados else {}
    app = Flask(__name__)
    apply_app_config(app)
    with app.app_context():
        pending = enroll(load_users(), args.listado, overrides, STORE, args.esperados)
        for email in pending:
            print('Pendiente de verificación:', email)
