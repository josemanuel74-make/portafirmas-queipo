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


## Configuración privada de las actas

Instala Poppler para disponer de `pdftotext` y `pdftoppm`. Copia los archivos privados
por un canal seguro junto a `app.py` y reinicia el servicio. No los añadas a Git.

- Define `PORTAFIRMA_DIRECTORY` en `.env` con el nombre del JSON de profesorado.
- Para horarios y módulos se utilizan `directorio-fenicia.json` y `directorio-modulos-fp-2026-2027.json`.
- En `directorio-firmas-local.json`, indica en `direccion` el nombre exacto de Dirección en el directorio.
  Sin esta identificación no se pueden preparar envíos de actas.
  Las excepciones opcionales de ESO 2026/27 son `tutorias` (grupo asociado a una lista
  de correo y nombre impreso), `religion` (correo, nombre, casilla, sello y nota)
  y `educacion_fisica` (correo y nombre para la firma sin sello visible).
  Conserva la configuración del centro al migrar y comprueba las casillas antes del envío.
