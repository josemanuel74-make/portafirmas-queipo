# Despliegue

## Objetivo

Esta guía describe un despliegue razonable para entorno interno o de pruebas. La aplicación está pensada para ejecutarse detrás de un servidor web o proxy inverso.

## Requisitos del servidor

- Python 3.11 o superior
- Acceso a SMTP
- AutoFirma en los equipos cliente que vayan a firmar
- Un entorno donde puedas mantener:
  - `.env`
  - `portafirmas.db`
  - `uploads/`
  - `signed_docs/`
  - `usuarios.xls`

## Preparación

```bash
git clone https://github.com/josemanuel74-make/portafirmas-queipo.git
cd portafirmas-queipo
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## Variables de entorno

Configura en `.env`:

- `SECRET_KEY`
- `ADMIN_USERNAME`
- `ADMIN_PASSWORD_HASH`
- `SMTP_SERVER`
- `SMTP_PORT`
- `SMTP_USER`
- `SMTP_PASS`
- `SENDER_EMAIL`

## Datos locales necesarios

Debes proporcionar:

- `usuarios.xls`
- directorios `uploads/` y `signed_docs/`

La base SQLite `portafirmas.db` se genera y mantiene localmente.

## Ejecución simple

```bash
source .venv/bin/activate
python3 app.py
```

## Ejecución recomendada

Para algo más estable, usa Gunicorn detrás de Nginx o Apache.

Ejemplo con Gunicorn:

```bash
source .venv/bin/activate
pip install gunicorn
gunicorn -w 2 -b 127.0.0.1:5002 app:app
```

## Reverse proxy

Puntos importantes:

- Mantener HTTPS si va a usarse fuera de una red local muy controlada.
- Preservar cabeceras estándar de proxy.
- Limitar acceso administrativo si procede.

## Persistencia

No pongas estos ficheros en almacenamiento efímero:

- `portafirmas.db`
- `uploads/`
- `signed_docs/`
- `usuarios.xls`
- `.env`

## Copias de seguridad

Haz backup periódico de:

- `portafirmas.db`
- `signed_docs/`
- `uploads/` si necesitas conservar originales
- `usuarios.xls`

## Actualización

```bash
git pull
source .venv/bin/activate
pip install -r requirements.txt
```

Reinicia después el proceso de Gunicorn o el servicio que uses.

## Observaciones

- Si cambias la estructura de `usuarios.xls`, tendrás que adaptar `user_directory.py`.
- Si cambias credenciales SMTP o admin, actualiza `.env`.
- Si publicas el servicio fuera de red interna, conviene endurecer cookies, proxy y autenticación.

