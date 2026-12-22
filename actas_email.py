"""Aviso de actas en texto y HTML. El enlace solo abre la bandeja."""
from collections import Counter
from html import escape
import os

REPLY_TO = 'je.ies.leopoldoqueipo@edumelilla.es'
AUTOFIRMA = 'https://firmaelectronica.gob.es/descargas'


def actas_message(groups, annex_count=0):
    inbox = os.environ.get('PUBLIC_BASE_URL', 'http://127.0.0.1:5002').rstrip('/') + '/inbox'
    count = len(groups)
    title = '1 acta pendiente de firma' if count == 1 else f'{count} actas pendientes de firma'
    if annex_count:
        parts = [f'{count} acta' + ('s' if count > 1 else '')] if count else []
        parts.append('1 anexo' if annex_count == 1 else f'{annex_count} anexos')
        title = ' y '.join(parts) + (' pendiente' if count + annex_count == 1 else ' pendientes') + ' de firma'
    subject = title + ' · IES Leopoldo Queipo'
    labels = [g if n == 1 else f'{g} ({n} actas)' for g, n in sorted(Counter(groups).items())]
    paper = ('También firmaremos las actas en papel. Además de firmarlas digitalmente, '
             'pasa por Jefatura de Estudios, donde ya están disponibles las copias para su firma. '
             'No hace falta que imprimas nada.')
    intro = 'Usa un ordenador con AutoFirma actualizado y tu certificado personal de la FNMT en vigor.'
    action = ('Pulsa «Firmar».' if count == 1 else
              'Si todas las actas de la bandeja te corresponden, pulsa «Firmar Todos» y confirma el listado. También puedes firmarlas una a una.')
    if annex_count:
        labels.append('1 Anexo VIII' if annex_count == 1 else f'{annex_count} anexos VIII')
        action = ('Pulsa «Firmar».' if count + annex_count == 1 else
                  'Si todos los documentos te corresponden, pulsa «Firmar Todos» y confirma el listado. También puedes firmarlos uno a uno.')
    steps = [
        ('Accede con tu correo', 'Escribe tu dirección @edumelilla.es y pulsa «Solicitar Código por Email».'),
        ('Introduce el código', 'Recibirás otro correo con seis cifras. Escríbelas en el mismo navegador y pulsa «Verificar y Entrar». El código caduca en 10 minutos. No lo compartas.'),
        ('Revisa y firma', ('Pulsa «Ver» para comprobar cada documento. ' if annex_count else 'Pulsa «Ver» para comprobar cada acta. ') + action),
        ('Elige tu certificado', 'Permite que el navegador abra AutoFirma y selecciona tu propio certificado. Mantén la ventana abierta hasta que termine el proceso.'),
    ]
    done = 'Al terminar, comprueba que la bandeja indique «No tienes firmas pendientes».'
    help_text = ('Si falta un grupo, aparece uno que no te corresponde o tienes problemas para firmar, '
                 f'escribe a Jefatura de Estudios a la dirección {REPLY_TO}. '
                 'Indica el grupo y la materia. No adjuntes actas ni datos del alumnado.')
    button = 'Acceder y firmar mis actas' if count > 1 else 'Acceder y firmar mi acta'
    if annex_count:
        button = 'Acceder a Portafirmas y firmar'
        help_text = ('Si falta algún documento, aparece uno que no te corresponde o tienes problemas para firmar, '
                     f'escribe a Jefatura de Estudios a {REPLY_TO}. No adjuntes documentos ni datos del alumnado.')
    paper_box = (f'<p style="padding:12px 14px;background:#fff5da;color:#63470b;border-left:3px solid #bd8100">{paper}</p>'
                 if count else '')
    plain = '\n\n'.join([
        'IES Leopoldo Queipo · Portafirmas', title, ' · '.join(labels), *([paper] if count else []), intro,
        button + '\n' + inbox, 'Descargar AutoFirma desde el portal oficial\n' + AUTOFIRMA,
        *[f'{i}. {heading}\n{text}' for i, (heading, text) in enumerate(steps, 1)],
        done, help_text, 'Gracias por tu colaboración.\nEquipo Directivo · IES Leopoldo Queipo',
    ])
    chips = ' '.join(
        f'<span style="display:inline-block;background:#e6f4f2;color:#075b56;padding:4px 10px;'
        f'border-radius:5px;margin:0 3px 5px 0;font-size:14px;font-weight:bold">{escape(g)}</span>'
        for g in labels)
    rows = ''.join(f"""
        <tr><td valign="top" width="36" style="padding:0 0 15px">
        <div style="width:26px;line-height:26px;text-align:center;border-radius:13px;background:#e5edf8;color:#184578;font-weight:bold">{i}</div></td>
        <td style="padding:0 0 15px;font-size:15px;line-height:22px"><strong style="color:#13365c">{heading}</strong><br>{text}</td></tr>"""
        for i, (heading, text) in enumerate(steps, 1))
    url = escape(inbox, quote=True)
    html = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title></head>
<body style="margin:0;background:#eef3f8;color:#304961;font-family:Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" style="padding:16px 8px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:610px;text-align:left;background:white;border-radius:12px">
<tr><td bgcolor="#123358" style="border-radius:12px 12px 0 0;padding:19px 24px;color:white;font-size:17px;font-weight:bold">
IES Leopoldo Queipo <span style="color:#a7e6da;font-weight:normal"> &nbsp; / &nbsp; Portafirmas</span></td></tr>
<tr><td style="padding:24px;font-size:15px;line-height:22px">
<h1 style="font-size:25px;line-height:31px;color:#123358;margin:0 0 12px">{title}</h1>
{chips}
{paper_box}
<p style="margin:12px 0 16px">{intro}</p>
<table role="presentation" cellspacing="0" cellpadding="0"><tr><td bgcolor="#006b60" style="border-radius:7px;mso-padding-alt:13px 20px">
<a href="{url}" style="display:inline-block;padding:13px 20px;color:white;font-size:16px;font-weight:bold;text-decoration:none">{button}</a></td></tr></table>
<p style="margin:12px 0 22px"><a href="{AUTOFIRMA}" style="color:#165698">Descargar AutoFirma desde el portal oficial</a></p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0">{rows}</table>
<div style="padding:12px 14px;background:#e6f4f2;color:#075b56;border-left:3px solid #007969">{done}</div>
<p style="margin:16px 0">{help_text.replace(REPLY_TO, '<a href="mailto:' + REPLY_TO + '" style="color:#165698;overflow-wrap:anywhere">' + REPLY_TO + '</a>')}</p>
Gracias por tu colaboración.<br><strong>Equipo Directivo · IES Leopoldo Queipo</strong>
</td></tr><tr><td style="padding:15px 24px;border-top:1px solid #dfe8ef;font-size:13px;line-height:19px;color:#52687e">
Si el botón no funciona, abre este enlace en tu navegador.<br>
<a href="{url}" style="color:#165698;word-break:break-all">{url}</a></td></tr></table>
</td></tr></table></body></html>"""
    return subject, plain, html
