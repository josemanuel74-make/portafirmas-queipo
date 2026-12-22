"""Incidencias por asignación activa. No se muestran documentos privados ni certificados."""
import json
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from db import fetch_all
from signature_validation import Rejected, ISSUER_LABELS

CLIENT_ERRORS = {
    'af_interrupted': 'Se interrumpió AutoFirma. Cerrar la aplicación y volver a elegir el certificado.',
    'af_memory': 'AutoFirma se quedó sin memoria. Cerrar otras aplicaciones y reintentar.',
    'af_response': 'AutoFirma no pudo procesar la respuesta. Reiniciar AutoFirma.',
    'af_store': 'Revisar el acceso al almacén de certificados y a la clave privada.',
    'af_unknown': 'AutoFirma devolvió un error sin detalle. Probar el modo compatible y otra acta.',
    'af_silent': 'AutoFirma no respondió en tres minutos. Comprobar si quedó una ventana abierta.',
    'af_batch': 'No se pudo iniciar el lote. Probar la firma individual.',
    'prepare_failed': 'No se pudo obtener el documento. Comprobar la conexión y recargar la bandeja.',
    'save_unknown': 'Respuesta de guardado perdida. Comprobar el estado antes de firmar de nuevo.',
    'upload_limit': 'La firma supera el límite de subida. Revisar el tamaño del PDF y la configuración del servidor.',
    'af_launch': 'El navegador no pudo abrir AutoFirma. Comprobar la instalación y permitir su apertura.',
    'af_timeout': 'AutoFirma no respondió a tiempo. Cerrar sus ventanas y volver a abrir la bandeja.',
    'af_io': 'AutoFirma comunicó un fallo de lectura o conexión.',
    'af_certificate': 'AutoFirma comunicó un problema con el certificado local.',
    'af_load': 'El navegador no cargó el componente de firma. Recargar la bandeja.',
    'af_stamp': 'El navegador no pudo crear el sello JPEG. Probar otro navegador.',
}

REASONS = {
    **CLIENT_ERRORS,
    'file_missing': 'No se puede leer el archivo de la solicitud. Revisar la copia del servidor.',
    'invalid_output': 'AutoFirma no devolvió un PDF válido. Comprobar la instalación.',
    'issuer': 'Emisor no reconocido. Seleccionar un certificado personal FNMT de Ciudadano o Sector Público.',
    'unavailable': 'No se pudo verificar el estado con la FNMT. Revisar la consulta antes de pedir otro certificado.',
    'stale_revision': 'Otra persona firmó antes. Abrir la versión actual y volver a firmar.',
    'autofirma': 'El navegador comunicó un fallo de AutoFirma. Revisar la instalación.',
    'rubric': 'AutoFirma rechazó la imagen de firma. Actualizar la bandeja y volver a intentarlo.',
    'slot': 'Revisar la casilla de firma del docente en el acta.',
}
DETAILS = {
    'path_relative': 'Nombre relativo de lista no reconocido',
    'path_directory': 'Nombre de directorio de lista no reconocido',
    'path_empty': 'Punto de distribución sin nombre',
    'path_name': 'Nombre de lista en formato no admitido',
    'path_protocol': 'Protocolo de lista no admitido',
    'path_no_scheme': 'Dirección de lista sin protocolo',
    'path_ldap': 'No se pudo identificar la partición LDAP',
    'path_missing': 'El certificado no indica dónde consultar la lista',
    'path_host': 'Servidor de listas no reconocido',
    'path_scheme': 'Tipo de dirección de la lista no compatible',
    'path_format': 'Formato de ruta de la lista no reconocido',
    'path_conflict': 'El certificado indica varias particiones incompatibles',
    'path': 'Sin ruta de consulta admitida', 'offline': 'Conexión interrumpida',
    'timeout': 'Tiempo de espera agotado', 'size': 'Lista demasiado grande',
    'format': 'Respuesta ilegible', 'expired': 'Lista fuera de vigencia',
    'incorrect': 'Lista sin firma válida del emisor', 'other': 'Fallo interno de verificación',
}


# Códigos de ProtocolInvocationLauncherErrorManager (clienteafirma).
# Los códigos desconocidos se muestran sin inventar una causa.
SAF_MESSAGES = {
    'SAF_00': 'AutoFirma no pudo leer los datos.',
    'SAF_02': 'Protocolo incompatible. Comprobar la versión de AutoFirma.',
    'SAF_03': 'AutoFirma no aceptó los parámetros de la petición.',
    'SAF_04': 'Operación no admitida.',
    'SAF_05': 'No se pudo guardar el resultado.',
    'SAF_06': 'Formato de firma no admitido.',
    'SAF_08': 'No se pudo acceder al almacén de certificados.',
    'SAF_09': 'AutoFirma no pudo generar la firma.',
    'SAF_11': 'AutoFirma no pudo devolver el resultado.',
    'SAF_13': 'Acceso local bloqueado.',
    'SAF_14': 'Versión de AutoFirma obsoleta.',
    'SAF_16': 'Fallo al recuperar los datos de la petición.',
    'SAF_18': 'No se pudo leer el certificado.',
    'SAF_19': 'No se encontraron certificados disponibles en el almacén.',
    'SAF_25': 'No se pudieron cargar los datos.',
    'SAF_27': 'Error al firmar el lote.',
    'SAF_28': 'AutoFirma no reconoce el PDF como válido.',
    'SAF_33': 'Contraseña del PDF incorrecta.',
    'SAF_34': 'El PDF contiene una firma sin registrar.',
    'SAF_35': 'El PDF está certificado.',
    'SAF_39': 'AutoFirma detectó una firma no válida.',
    'SAF_41': 'No se cumple la versión mínima de AutoFirma.',
    'SAF_43': 'Error al colocar la firma visible.',
    'SAF_45': 'No se pudo abrir la conexión local de AutoFirma.',
    'SAF_46': 'Identificador de sesión no válido.',
    'SAF_48': 'AutoFirma detectó un posible problema de integridad del PDF.',
    'SAF_51': 'Tipo de clave incompatible.',
    'SAF_52': 'El almacén de certificados está bloqueado.',
}
AF_TYPES = (
    'java.lang.Exception', 'java.lang.IOException', 'java.io.IOException',
    'java.lang.IllegalArgumentException', 'java.lang.InterruptedException',
    'java.lang.NoSuchMethodException', 'java.lang.UnsupportedOperationException',
    'java.util.concurrent.TimeoutException', 'java.security.cert.CertificateException',
    'es.gob.afirma.standalone.ApplicationNotFoundException',
    'TypeError', 'ReferenceError', 'SecurityError', 'NetworkError', 'Error',
)


def client_details(data):
    if not isinstance(data, dict) or data.get('reason') not in ('autofirma', 'rubric', *CLIENT_ERRORS):
        return None
    details = {'reason': data['reason']}
    for field in ('code', 'exception', 'mode', 'phase'):
        value = data.get(field)
        if value is None:
            continue
        if not isinstance(value, str):
            return None
        if field == 'code':
            if not re.fullmatch(r'SAF_[0-9]{2,3}', value):
                return None
        elif value not in {'exception': AF_TYPES, 'mode': ('bulk','single','compatible'),
                           'phase': ('select','after_select','invoke','callback','load','stamp','prepare','save')}[field]:
            return None
        details[field] = value
    return details


def client_summary(info):
    details = client_details(info)
    if not details:
        return ''
    labels = [details.get('code'), details.get('exception'),
              {'bulk':'Lote','single':'Individual','compatible':'Individual compatible'}.get(details.get('mode')),
              {'select':'Selección del certificado','after_select':'Firma tras elegir certificado',
               'prepare':'Preparación del PDF','save':'Guardado del PDF','invoke':'Inicio de AutoFirma','callback':'Respuesta de AutoFirma',
               'load':'Carga de AutoFirma','stamp':'Generación del sello'}.get(details.get('phase'))]
    return ' · '.join(filter(None, labels))


def incidents():
    rows = fetch_all("""
        SELECT s.id,s.user_name,s.user_email,s.status,s.signature_date,a.grupo,
               l.created_at,l.details_json,l.action,
               (SELECT count(*) FROM signatures p WHERE p.user_email=s.user_email
                AND p.status='PENDING' AND p.document_id NOT LIKE 'prueba-%') pending
        FROM audit_logs l JOIN signatures s ON s.id=l.target_id AND s.user_email=l.actor_id
        JOIN documents d ON d.id=s.document_id
        LEFT JOIN actas_sent a ON a.doc_id=d.id
        WHERE l.target_type='signature' AND l.status='FAILURE'
          AND l.action IN ('signature_rejected','sign_document','autofirma_error')
          AND s.status IN ('PENDING','SIGNED') AND d.id NOT LIKE 'prueba-%'
        ORDER BY l.id DESC
    """)
    people = {}
    seen = set()
    for r in rows:
        key = (r['user_email'], r['status'])
        person = people.setdefault(key, dict(name=r['user_name'], pending=r['pending'],
                                             attempts=0, items=[]))
        person['attempts'] += 1
        if r['id'] in seen:
            continue
        seen.add(r['id'])
        try:
            info = json.loads(r['details_json'] or '{}')
        except ValueError:
            info = {}
        reason = info.get('reason') if isinstance(info, dict) else None
        message = REASONS.get(reason) or Rejected.messages.get(reason, 'Revisar la firma en auditoría.')
        summary = ''
        if r['action'] == 'autofirma_error':
            summary = client_summary(info)
            if reason == 'autofirma':
                message = SAF_MESSAGES.get(info.get('code'), 'AutoFirma comunicó un fallo sin causa específica.')
            if reason == 'rubric' and not info.get('code'):
                message = 'Fallo de firma registrado con la versión anterior. Sin detalle confirmado.'
        if reason == 'issuer' and info.get('diagnostic') in ISSUER_LABELS:
            summary = 'Emisor declarado (sin verificar) · ' + ISSUER_LABELS[info['diagnostic']]
        if reason == 'unavailable' and info.get('stage') in ('personal', 'autoridad'):
            code = info.get('diagnostic', '')
            detail = DETAILS.get(code) or ('HTTP ' + code[5:] if code.startswith('http_') and code[5:].isdigit() else 'Sin detalle')
            message = f"FNMT · {info['stage']} · {detail}"
        date = datetime.fromisoformat(r['created_at']).replace(tzinfo=timezone.utc)
        person['items'].append(dict(group=r['grupo'] or 'Documento individual',
                                    time=date.astimezone(ZoneInfo('Europe/Madrid')).strftime('%d/%m/%Y %H:%M:%S'), summary=summary,
                                    message=message))
    return {state: [v for (_, status), v in people.items() if status == state]
            for state in ('PENDING', 'SIGNED')}
