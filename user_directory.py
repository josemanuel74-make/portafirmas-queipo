import json
import re
from pathlib import Path
import pandas as pd
import os
from flask import current_app
from db import get_db

from security import normalize_email


def _read_excel_sheet(path, sheet_name):
    return pd.read_excel(path, sheet_name=sheet_name)


def _load_group_directory(path):
    grouped_df = _read_excel_sheet(path, 'Profesores-grupo')
    grouped_df.columns = [str(column).strip() for column in grouped_df.columns]

    users_by_email = {}
    for record in grouped_df.to_dict(orient='records'):
        email = normalize_email(record.get('Correo'))
        name = str(record.get('Profesores', '')).strip()
        group = str(record.get('Grupo', '')).strip()
        if not email or not name:
            continue
        user = users_by_email.setdefault(email, {
            "nombre": name,
            "email": email,
            "groups": set(),
        })
        if group:
            user["groups"].add(group)

    try:
        extra_df = _read_excel_sheet(path, 'Profesores-correo')
        extra_df.columns = [str(column).strip() for column in extra_df.columns]
        for record in extra_df.to_dict(orient='records'):
            email = normalize_email(record.get('Correo electrónico'))
            name = str(record.get('Empleado/a', '')).strip()
            if not email or not name:
                continue
            user = users_by_email.setdefault(email, {
                "nombre": name,
                "email": email,
                "groups": set(),
            })
            if not user["nombre"]:
                user["nombre"] = name
    except ValueError:
        pass

    users = []
    for user in users_by_email.values():
        users.append({
            "nombre": user["nombre"],
            "email": user["email"],
            "groups": sorted(user["groups"]),
        })

    users.sort(key=lambda user: (user["nombre"].lower(), user["email"]))
    return users


def _load_legacy_directory(path):
    df = pd.read_excel(path)
    header_row_idx = df[df.iloc[:, 0] == 'Empleado/a'].index[0]
    df_clean = df.iloc[header_row_idx + 1:].copy()
    df_clean.columns = ['nombre', 'email']
    df_clean = df_clean.dropna()

    users = []
    for record in df_clean.to_dict(orient='records'):
        email = normalize_email(record['email'])
        if not email:
            continue
        users.append({
            "nombre": str(record['nombre']).strip(),
            "email": email,
            "groups": [],
        })
    users.sort(key=lambda user: (user["nombre"].lower(), user["email"]))
    return users


def directory_rows(db):
    directory = os.getenv("PORTAFIRMA_DIRECTORY")
    if directory:
        users = json.loads((Path(__file__).parent / directory).read_text(encoding="utf-8"))
    else:
        users = _load_excel_users()

    seen = set()
    for user in users:
        email = normalize_email(user["email"])
        if not re.fullmatch(r"[a-z0-9._%+-]+@edumelilla[.]es", email) or email in seen:
            raise ValueError("El directorio contiene correos duplicados o ajenos a edumelilla.es")
        seen.add(email)
        user["email"] = email
    rows = {u['email']: dict(active=True, department='', tutors=[], cover='') | u for u in users}
    for row in db.execute('SELECT profile FROM roster_changes ORDER BY id'):
        profile = json.loads(row['profile'])
        rows[profile['email']] = profile
    return rows


def load_users():
    with get_db() as db:
        rows = directory_rows(db)
    active = {k: u for k, u in rows.items() if u['active']}
    for u in active.values():
        u['departments'] = [u['department']] if u['department'] else []
    for u in rows.values():
        substitute = active.get(u['cover'])
        if substitute:
            for field in ('groups', 'tutors'):
                substitute[field] = sorted(set(substitute[field] + u[field]))
            if u['department'] and u['department'] not in substitute['departments']:
                substitute['departments'].append(u['department'])
    return sorted(active.values(), key=lambda u: u['nombre'].casefold())


def _load_excel_users():
    group_source = current_app.config['GROUP_SOURCE_FILE']
    if os.path.exists(group_source):
        return _load_group_directory(group_source)
    return _load_legacy_directory(current_app.config['USER_SOURCE_FILE'])


def get_allowed_user_map():
    return {user['email']: user for user in load_users()}


def load_groups():
    groups = {}
    for user in load_users():
        for group in user.get('groups', []):
            info = groups.setdefault(group, {"name": group, "emails": set()})
            info["emails"].add(user["email"])

    result = []
    for group, info in groups.items():
        result.append({
            "name": group,
            "count": len(info["emails"]),
        })
    result.sort(key=lambda item: item["name"])
    return result
