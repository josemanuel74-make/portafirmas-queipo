import os
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


def send_email(to_email, subject, body, html_body=None, *, reply_to=None):
    smtp_user = os.environ.get('SMTP_USER')
    smtp_pass = os.environ.get('SMTP_PASS')
    smtp_server = os.environ.get('SMTP_SERVER', 'smtp.gmail.com')
    smtp_port = int(os.environ.get('SMTP_PORT', 587))
    sender_email = os.environ.get('SENDER_EMAIL', smtp_user)

    if not smtp_user or not smtp_pass:
        print("ERROR: SMTP_USER o SMTP_PASS no configurados.")
        return False

    try:
        print(f"DEBUG: Conectando a {smtp_server}:{smtp_port}...")
        msg = MIMEMultipart('alternative' if html_body else 'mixed')
        msg['From'] = f"Portafirmas Queipo <{sender_email}>"
        msg['To'] = to_email
        msg['Subject'] = subject
        if reply_to:
            msg['Reply-To'] = reply_to
        msg.attach(MIMEText(body, 'plain', 'utf-8'))

        if html_body:
            msg.attach(MIMEText(html_body, 'html', 'utf-8'))

        with smtplib.SMTP(smtp_server, smtp_port, timeout=10) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)

        print(f"OK: Email enviado correctamente a {to_email}")
        return True
    except Exception as exc:
        print(f"ERROR: No se pudo enviar email a {to_email}. Motivo: {exc}")
        return False


def send_notification_email(email, name, doc_name):
    public_base_url = os.environ.get('PUBLIC_BASE_URL', 'http://127.0.0.1:5002').rstrip('/')
    inbox_url = f"{public_base_url}/inbox"
    subject = f"Nuevo documento para firmar: {doc_name}"
    body = (
        f"Hola {name},\n\n"
        f"Tienes un nuevo documento pendiente de firma en el Portafirmas: {doc_name}.\n\n"
        "Accede al sistema para revisarlo y firmarlo con tu certificado digital en esta dirección:\n"
        f"{inbox_url}\n\n"
        "Este es un mensaje automático."
    )
    return send_email(email, subject, body)


def send_login_code_email(email, token, role):
    area = 'Administración' if role == 'admin' else 'Bandeja de firma'
    return send_email(email, f'Acceso a Portafirmas · {area}',
                      f'Código de un solo uso para {area} en Portafirmas Queipo\n\n{token}\n\n'
                      'Caduca en 10 minutos. Escríbelo en el navegador donde lo pediste. '
                      'No lo compartas. Si no lo solicitaste, ignora el mensaje.')
