"""Casillas de firma en actas con texto de Fenicia. Medidas en puntos PDF."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unicodedata
import xml.etree.ElementTree as ET


def tokens(s):
    return sorted(re.findall('[A-Z0-9]+', unicodedata.normalize('NFD', s.upper()).encode('ascii', 'ignore').decode()))


def positions(path):
    tool = shutil.which('pdftotext') or '/opt/homebrew/bin/pdftotext'
    try:
        result = subprocess.run([tool, '-bbox', '-enc', 'UTF-8', '-' if isinstance(path, bytes) else str(path), '-'],
                                input=path if isinstance(path, bytes) else None,
                                capture_output=True, check=True, timeout=15)
        root = ET.fromstring(result.stdout)
    except (OSError, subprocess.SubprocessError, ET.ParseError):
        return []
    boxes = []
    for page_num, page in enumerate(root.findall('.//{*}page'), 1):
        words = [(float(w.get('xMin')), float(w.get('yMin')), float(w.get('yMax')), w.text or '')
                 for w in page.findall('.//{*}word')]
        # Exportación A4 apaisada del centro (también con /Rotate 90).
        width, height = sorted(float(page.get(k)) for k in ('width', 'height'))
        if abs(width-595)>1 or abs(height-842)>1:
            continue
        fp_grid = 'Una firma por docente' in ' '.join(t for _,_,_,t in words)
        for x,y,_,label in words:
            if label.strip().lower() not in ('fdo.:','fdo:'):
                continue
            if round(x) in range(44,710,95) and fp_grid:
                # FP: una única casilla por nombre, también para tutoría y dirección.
                column=(round(x)-44)//95
                cell=[(a,b,c,t) for a,b,c,t in words if x-1<=a<x+89 and y-41<=b<=y+9]
                name=' '.join(t for a,b,c,t in cell if b>=y-.5 and t!=label)
                top=int(595-y+2)
                if name and not any(b<595-top and c>595-top-7 for a,b,c,t in cell):
                    boxes.append(dict(page=page_num,x=round(x),y=top,h=7,name=tokens(name),
                                      label=name,subject=[],director=column==0 and any(t=='DIRECCIÓN' for a,b,c,t in cell),
                                      tutor=column==0 and any(t=='TUTORA' for a,b,c,t in cell)))
                continue
            bach_head = round(x)==43
            left = 40 if bach_head else round(x)-6
            if left < 38 or left+95 > 805:
                continue
            cell = [(a,b,c,t) for a,b,c,t in words if left<=a<left+94 and y-41<=b<=y+9]
            director = any(t=='DIRECTORA' for a,b,c,t in cell)
            tutor = any(t=='TUTORA' for a,b,c,t in cell)
            start = y-8.5 if (director or tutor) and not bach_head else y-.5
            name = ' '.join(t for a,b,c,t in cell if b>=start and t!=label and t not in ('D.','Dña.'))
            if not name:
                continue
            bottom = int(595-start+1)
            h = 8 if director else 9
            # El sello debe quedar íntegramente dentro del espacio sin texto.
            if any(b < 595-bottom and c > 595-bottom-h for a,b,c,t in cell):
                continue
            boxes.append(dict(page=page_num,x=left+4,y=bottom,h=h,name=tokens(name),label=name,
                              director=director,tutor=tutor,
                              subject=tokens(' '.join(t for a,b,c,t in cell if b<start))))
    return boxes


def slot_for(boxes, name, director):
    valid = [b for b in boxes if b['director']==director and b['name']==tokens(name)]
    return min(valid, key=lambda b:(not b['tutor'], b['page'], -b['y'], b['x']), default=None)


def adjacent_stamp(boxes, primary):
    """Una imagen PAdES solo puede ocupar una franja continua del mismo docente."""
    if primary.get('director') or primary.get('signer') or primary.get('h') != 9 or not primary.get('name'):
        return primary
    matches = sorted((b for b in boxes if not b['director'] and b['name'] == primary['name']),
                     key=lambda b: b['x'])
    if len(matches) < 2 or primary not in matches:
        return primary
    start = matches[0]['x']
    if any(b['page'] != primary['page'] or b['y'] != primary['y'] or b['h'] != 9
           or b['x'] != start + i * 95 for i, b in enumerate(matches)):
        return primary
    end = matches[-1]['x'] + 86
    if any(b not in matches and b['page'] == primary['page']
           and b['x'] < end and b['x'] + 86 > start
           and b['y'] < primary['y'] + 9 and b['y'] + b['h'] > primary['y'] for b in boxes):
        return primary
    return dict(primary, x=start, copies=len(matches))


def params(box):
    x,y=box['x'],box['y']
    return '\n'.join([
        'signaturePage='+str(box['page']),
        'signaturePositionOnPageLowerLeftX='+str(x),
        'signaturePositionOnPageLowerLeftY='+str(y),
        'signaturePositionOnPageUpperRightX='+str(x+86+95*(box.get('copies', 1)-1)),
        'signaturePositionOnPageUpperRightY='+str(y+box['h']),
        'signingReason=Firma de acta en Portafirmas Queipo',
        'layer2Text=', 'layer4Text=', ''
    ])

CONFIG_PATH = Path(__file__).with_name('directorio-firmas-local.json')
CONFIG = json.loads(CONFIG_PATH.read_text(encoding='utf-8')) if CONFIG_PATH.exists() else {}
DIRECTOR_NAME = CONFIG.get('direccion', '')
RELIGION = CONFIG.get('religion')
PHYSICAL_EDUCATION = CONFIG.get('educacion_fisica')
RELIGION_GROUPS = {'E_1B', 'E_1C', 'E_1D', 'E_2C'}
TUTORS = CONFIG.get('tutorias', {})


def exceptions_for(text, boxes):
    """Only these assignments may override ordinary matching in ESO 2026/27."""
    header = text.split('\f', 1)[0].upper()
    groups = set(re.findall(r'\bGRUPO\s*:\s*(\w+)', header))
    if (len(groups) != 1 or 'EDUCACIÓN SECUNDARIA OBLIGATORIA' not in header
            or not re.search(r'CURSO ACADÉMICO:\s*2026/2027\b', header)
            or not any(b['director'] for b in boxes)):
        return '', {}
    group = groups.pop()
    rules = {}
    if group in TUTORS:
        email, printed = TUTORS[group]
        short = [b for b in boxes if b['tutor'] and b['name']==tokens(printed)]
        if len(short)==1:
            rules[email] = (short[0], 'Tutoría · nombre abreviado en el acta')
    if 'PENDIENTES' in header or not any(not b['director'] and not b['tutor'] for b in boxes):
        return group, rules
    if RELIGION and group in RELIGION_GROUPS and not slot_for(boxes, RELIGION['nombre'], False):
        religion = [b for b in boxes if not b['director'] and not b['tutor']
                    and b['name']==tokens(RELIGION['casilla'])
                    and b['subject']==tokens('Religión Católica')]
        if len(religion)==1:
            rules[RELIGION['correo']] = (dict(religion[0], signer=RELIGION['sello']),
                              RELIGION['nota'])
    if (PHYSICAL_EDUCATION and re.fullmatch(r'E_2[A-I]', group) and 'SEGUNDO CURSO' in header
            and not slot_for(boxes, PHYSICAL_EDUCATION['nombre'], False)):
        rules[PHYSICAL_EDUCATION['correo']] = (None, 'Educación Física · firma electrónica sin sello visible')
    return group, rules
