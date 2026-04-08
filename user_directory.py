import pandas as pd
from flask import current_app

from security import normalize_email


def load_users():
    df = pd.read_excel(current_app.config['USER_SOURCE_FILE'])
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
        })
    return users


def get_allowed_user_map():
    return {user['email']: user for user in load_users()}
