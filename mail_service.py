import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


def send_email(to_email, subject, body):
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
        msg = MIMEMultipart()
        msg['From'] = f"Portafirmas Queipo <{sender_email}>"
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain', 'utf-8'))

        with smtplib.SMTP(smtp_server, smtp_port, timeout=10) as server:
            server.starttls()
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


def send_login_code_email(email, token):
    subject = f"Tu código de acceso: {token}"
    body = (
        "Hola,\n\n"
        f"Tu código de acceso para el Portafirmas es: {token}\n\n"
        "Este código caducará en 10 minutos."
    )
    return send_email(email, subject, body)
