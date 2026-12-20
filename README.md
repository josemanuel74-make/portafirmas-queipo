# Portafirmas Queipo

Aplicación web en Flask para distribuir un PDF a varios profesores, recoger sus firmas con AutoFirma y mantener un único documento final compartido con firmas acumuladas.

## Resumen

El proyecto está orientado a un flujo de portafirmas interno:

- un administrador sube un documento PDF,
- selecciona a los profesores firmantes,
- cada profesor accede a su bandeja con un código enviado por correo,
- las firmas se van aplicando sobre una versión acumulada del mismo documento,
- el sistema registra seguimiento y auditoría de acciones.

## Funcionalidades actuales

- Acceso administrativo independiente de la bandeja del firmante.
- Subida de documentos PDF y selección de múltiples firmantes.
- Directorio de profesorado cargado desde `usuarios.xls`.
- Bandeja de firma con acceso por código temporal enviado por email.
- Firma múltiple sobre un documento compartido.
- Control de concurrencia para evitar sobrescribir firmas si dos usuarios intentan firmar una versión antigua.
- Dashboard administrativo con estado de firmas y auditoría.
- Protección CSRF y códigos de acceso de un solo uso.

## Arquitectura

Estructura principal del proyecto:

- [app.py](/Users/jose/Library/CloudStorage/OneDrive-DirecciónProvincialdeMelilla/Proyectos/Portafirma-Queipo/app.py): rutas y orquestación del flujo principal.
- [settings.py](/Users/jose/Library/CloudStorage/OneDrive-DirecciónProvincialdeMelilla/Proyectos/Portafirma-Queipo/settings.py): configuración de aplicación y rutas locales.
- [security.py](/Users/jose/Library/CloudStorage/OneDrive-DirecciónProvincialdeMelilla/Proyectos/Portafirma-Queipo/security.py): validaciones, sesión admin y CSRF.
- [db.py](/Users/jose/Library/CloudStorage/OneDrive-DirecciónProvincialdeMelilla/Proyectos/Portafirma-Queipo/db.py): acceso SQLite e inicialización de tablas.
- [mail_service.py](/Users/jose/Library/CloudStorage/OneDrive-DirecciónProvincialdeMelilla/Proyectos/Portafirma-Queipo/mail_service.py): notificaciones y envío de códigos.
- [user_directory.py](/Users/jose/Library/CloudStorage/OneDrive-DirecciónProvincialdeMelilla/Proyectos/Portafirma-Queipo/user_directory.py): carga del directorio de profesores.
- [templates/](/Users/jose/Library/CloudStorage/OneDrive-DirecciónProvincialdeMelilla/Proyectos/Portafirma-Queipo/templates): vistas HTML.
- [static/](/Users/jose/Library/CloudStorage/OneDrive-DirecciónProvincialdeMelilla/Proyectos/Portafirma-Queipo/static): CSS y JavaScript.

## Requisitos

- Python 3.11 o superior
- AutoFirma instalado en los equipos firmantes
- Certificado digital disponible para firmar
- Cuenta SMTP válida para códigos de acceso y notificaciones

## Instalación local

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configuración

1. Copia el archivo de ejemplo:

```bash
cp .env.example .env
```

2. Rellena las variables necesarias:

- `SECRET_KEY`
- `ADMIN_EMAILS` con los correos institucionales autorizados separados por comas
- `SEND_ENABLED=0` mantiene pausados los envíos a firma
- `PUBLIC_BASE_URL` con la URL HTTPS del servicio en producción
- `SMTP_SERVER`
- `SMTP_PORT`
- `SMTP_USER`
- `SMTP_PASS`
- `SENDER_EMAIL`

3. Coloca el fichero `usuarios.xls` con el directorio real del profesorado.

## Ejecución

```bash
source .venv/bin/activate
python3 app.py
```

La aplicación queda disponible en:

- [http://127.0.0.1:5002](http://127.0.0.1:5002)

## Accesos

- Administración: `/admin/login`
- Bandeja del firmante: `/inbox`

## Flujo de firma

1. El administrador sube un PDF y selecciona a los profesores firmantes.
2. Cada firmante recibe notificación y accede a su bandeja.
3. Cada firma se aplica sobre la última versión acumulada del documento.
4. Si otro profesor ya firmó antes, el sistema obliga a reabrir la versión actual para no sobrescribir firmas previas.

## Auditoría

El sistema guarda eventos de auditoría en SQLite para:

- accesos administrativos,
- solicitud y validación de códigos,
- subida de documentos,
- firmas realizadas,
- borrado de documentos.

## Seguridad

- `.env`, base de datos, PDFs y directorios de trabajo están excluidos del repositorio.
- Las acciones de escritura usan token CSRF.
- El acceso admin se protege con un código por correo de ocho cifras válido durante diez minutos.

## Datos no versionados

No se suben al repositorio:

- `.env`
- `portafirmas.db`
- `uploads/`
- `signed_docs/`
- `usuarios.xls`
- PDFs reales

## Despliegue

La guía de despliegue está en:

- [docs/DEPLOYMENT.md](/Users/jose/Library/CloudStorage/OneDrive-DirecciónProvincialdeMelilla/Proyectos/Portafirma-Queipo/docs/DEPLOYMENT.md)

## Evolución del proyecto

El repositorio ya incluye plantillas de issues para:

- bugs,
- nuevas funcionalidades,
- tareas técnicas.

## Licencia

Pendiente de definir.
