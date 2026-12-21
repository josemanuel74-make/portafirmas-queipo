"""Incidencias por asignación activa. No se muestran documentos privados ni certificados."""
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from db import fetch_all
from signature_validation import Rejected

CLIENT_ERRORS = {
    'af_launch': 'El navegador no pudo abrir AutoFirma. Comprobar la instalación y permitir su apertura.',
    'af_timeout': 'AutoFirma no respondió a tiempo. Cerrar sus ventanas y volver a abrir la bandeja.',
    'af_io': 'AutoFirma comunicó un fallo de lectura o conexión.',
    'af_certificate': 'AutoFirma comunicó un problema con el certificado local.',
    'af_load': 'El navegador no cargó el componente de firma. Recargar la bandeja.',
    'af_stamp': 'El navegador no pudo crear el sello JPEG. Probar otro navegador.',
}

REASONS = {
    **CLIENT_ERRORS,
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


def incidents():
    rows = fetch_all("""
        SELECT s.id,s.user_name,s.user_email,s.status,s.signature_date,a.grupo,
               l.created_at,l.details_json,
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
        if reason == 'unavailable' and info.get('stage') in ('personal', 'autoridad'):
            code = info.get('diagnostic', '')
            detail = DETAILS.get(code) or ('HTTP ' + code[5:] if code.startswith('http_') and code[5:].isdigit() else 'Sin detalle')
            message = f"FNMT · {info['stage']} · {detail}"
        date = datetime.fromisoformat(r['created_at']).replace(tzinfo=timezone.utc)
        person['items'].append(dict(group=r['grupo'] or 'Documento individual',
                                    time=date.astimezone(ZoneInfo('Europe/Madrid')).strftime('%d/%m/%Y %H:%M'),
                                    message=message))
    return {state: [v for (_, status), v in people.items() if status == state]
            for state in ('PENDING', 'SIGNED')}
