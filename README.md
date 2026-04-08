# Portafirmas Queipo

Aplicación web en Flask para enviar un documento PDF a varios profesores, recoger firmas digitales con AutoFirma y mantener una única versión firmada acumulada del documento.

## Qué hace

- Subida administrativa de documentos PDF.
- Selección de múltiples profesores firmantes.
- Bandeja de firma para el profesor con acceso por código enviado por correo.
- Firma múltiple sobre un documento compartido.
- Control de concurrencia para evitar sobrescribir firmas si dos profesores firman casi a la vez.
- Dashboard administrativo con seguimiento y auditoría.

## Requisitos

- Python 3
- AutoFirma instalado en el equipo del firmante
- Certificado digital disponible para firmar
- Configuración SMTP válida para envío de códigos y notificaciones

## Instalación

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configuración

1. Crea un archivo `.env` a partir de `.env.example`.
2. Rellena las variables de entorno necesarias.
3. Añade el fichero `usuarios.xls` con el directorio de profesores.

## Ejecución

```bash
source .venv/bin/activate
python3 app.py
```

La aplicación queda disponible en `http://127.0.0.1:5002`.

## Accesos

- Administración: `/admin/login`
- Bandeja de firma: `/inbox`

## Notas

- No se incluyen en el repositorio datos reales, PDFs firmados, base de datos local ni credenciales.
- El proyecto usa SQLite en local.
- El fichero `usuarios.xls` no se versiona porque contiene datos de personal.
