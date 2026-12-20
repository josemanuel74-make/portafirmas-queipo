"""Cuadrícula de firmas para las actas parciales de FP del centro."""
from collections import Counter
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import subprocess

from PIL import Image, ImageChops
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.pdfmetrics import stringWidth
from fenicia_slots import positions, tokens

SOURCE = Path(__file__).with_name('directorio-modulos-fp-2026-2027.json')
FOOTER = re.compile(rb'\n%PF-FP-1 (\d+) ([0-9a-f]{64})\n(?=startxref\s+\d+\s+%%EOF\s*\Z)')


def original(data):
    """Reconoce nuestras copias sin firmar para no añadir otra cuadrícula."""
    mark = FOOTER.search(data)
    if not mark:
        return data
    size = int(mark[1])
    if not 0 < size < mark.start() or hashlib.sha256(data[:mark.start()]+data[mark.end():]).hexdigest().encode()!=mark[2]:
        raise ValueError('Copia de FP alterada. Usa el original de Fenicia.')
    base = data[:size]
    if not base.rstrip().endswith(b'%%EOF'):
        raise ValueError('No se pudo recuperar el original de FP.')
    return base


def is_fp(text):
    header = ' '.join(text.split('\f')[0][:2100].upper().split())
    return 'EVALUACIÓN PARCIAL' in header and ('CICLO FORMATIVO' in header or 'CURSO DE ESPECIALIZACIÓN' in header or 'FORMACIÓN PROFESIONAL' in header)


def version():
    return hashlib.sha256(SOURCE.read_bytes()).hexdigest()


def plan(text, users, director):
    if not is_fp(text):
        return None
    header = text.split('\f')[0].upper()
    groups = set(re.findall(r'\bGRUPO:\s*(\w+)', header))
    if len(groups)!=1 or not re.search(r'AÑO ACADÉMICO:\s*2026/2027', header):
        raise ValueError('Comprueba el grupo y el curso de FP. Se espera 2026/2027.')
    group = groups.pop()
    if 'FIRMAS DEL PROFESORADO' in text or not SOURCE.is_file():
        raise ValueError('Usa el original de Fenicia y comprueba el directorio de módulos de FP.')
    catalog = json.loads(SOURCE.read_text(encoding='utf8')).get(group)
    if not catalog:
        raise ValueError('No se han cargado módulos para este grupo de FP.')
    codes = set(re.findall(r'\b(?:[DE]\d{5}|OP\d+)\b', text))
    expected = {k for modules in catalog.values() for k in modules}
    if expected!=codes:
        raise ValueError('Los módulos del PDF difieren de los registrados en Fenicia. Revisa el grupo.')
    team = {u['email']:u for u in users if group in u['groups']}
    if set(team)!=set(catalog):
        raise ValueError('El equipo de FP ha cambiado. Revisa las asignaciones de módulos antes de firmar.')
    tutors = [e for e,u in team.items() if group in u['tutors']]
    if len(tutors)!=1 or director in team:
        raise ValueError('Revisa la tutoría y Dirección antes de preparar el acta de FP.')
    return dict(version=version(), group=group, tutor=tutors[0], modules=catalog, director=director, codes=sorted(codes))


def cells(plan, users, emails):
    selected = set(emails) | {plan['director']}
    tutor, director = plan['tutor'], plan['director']
    mapped = plan['modules']
    if tutor not in selected or not selected <= set(mapped) | {director}:
        raise ValueError('Revisa los firmantes de FP y la tutoría del grupo.')
    if any(not m and e not in selected for e,m in mapped.items()):
        raise ValueError('Falta la tutoría dual de FP.')
    if {k for e in selected for k in mapped.get(e,{})}!=set(plan['codes']):
        raise ValueError('Hay módulos sin firmante. Revisa la selección de FP.')
    names = {u['email']:u['nombre'] for u in users}
    if len(selected)>16 or len({tuple(tokens(names[e])) for e in selected})!=len(selected):
        raise ValueError('Revisa el número de casillas o los nombres duplicados de FP.')
    order = iter(sorted(selected-{tutor,director},key=lambda e:names[e].casefold()))
    for i in range(16):
        e = tutor if i==0 else director if i==8 else next(order,None)
        if e:
            mods = mapped.get(e,{})
            yield i, names[e], list(mods), list(mods.values())


def free_area(data, number):
    # Rasterizar también líneas, fondos y anotaciones. Reservar el pie de Fenicia.
    result = subprocess.run([shutil.which('pdftoppm') or '/opt/homebrew/bin/pdftoppm',
                             '-f',str(number),'-l',str(number),'-scale-to','1684',
                             '-singlefile','-gray','-'],input=data,capture_output=True,timeout=18,check=True)
    im = Image.open(BytesIO(result.stdout)).convert('L')
    if im.width!=1684 or abs(im.height-1190)>2:
        raise ValueError('El formato de página de FP no es el previsto.')
    area = im.crop((76,0,1606,1126))
    bbox = ImageChops.invert(area).getbbox()
    return (bbox[3]+1)//2 if bbox else 0


def overlay(entries, bottom):
    height = min(54, (563-bottom-15)//2)
    if height < 38:
        raise ValueError('No hay espacio libre suficiente en esta acta. No se ha cubierto contenido.')
    top = min(bottom+24,563-2*height-11)
    buf = BytesIO()
    c = Canvas(buf,pagesize=(842,595),invariant=True)
    c.setLineWidth(.48)
    c.setFillGray(.85)
    c.rect(40,595-top-11,760,11,fill=1)
    c.setFillGray(0)
    c.setFont('Helvetica',7.7)
    c.drawCentredString(420,595-top-8,'FIRMAS DEL PROFESORADO     (Códigos de módulo según el acta. Una firma por docente)')
    y0 = 595-top-11
    c.grid([40+95*i for i in range(9)],[y0,y0-height,y0-2*height])

    def write(x,y,text,maxwidth,size=7,center=False):
        scale=min(size,maxwidth/stringWidth(text,'Helvetica',1))
        if scale<5.3:
            raise ValueError('No cabe el texto de una casilla de FP.')
        c.setFont('Helvetica',scale)
        (c.drawCentredString if center else c.drawString)(x,y,text)
    for i,name,codes,titles in entries:
        x = 40+95*(i%8)
        y = y0-height*(i//8)
        if i==8:
            lines=['V.º B.º   DIRECCIÓN']
        elif i==0:
            lines=['EL TUTOR / LA TUTORA',' · '.join(codes)]
        elif not codes:
            lines=['TUTORÍA DUAL']
        else:
            lines=[' · '.join(codes[j:j+2]) for j in range(0,len(codes),2)]
            if len(codes)==1 and height>=51:
                title=titles[0]
                parts=title.split()
                cut=min(range(1,len(parts)+1),key=lambda j:max(len(' '.join(parts[:j])),len(' '.join(parts[j:]))))
                two=[' '.join(parts[:cut]),' '.join(parts[cut:])]
                if all(stringWidth(s,'Helvetica',5.5)<89 for s in two):
                    lines += [s for s in two if s]
        if len(lines)>3 or (len(lines)>2 and height<49):
            raise ValueError('Demasiados módulos para esta casilla de FP.')
        for j,s in enumerate(lines):
            write(x+47.5,y-6.3-j*6.4,s,89,6.1,True)
        last,_,first=name.partition(',')
        write(x+4,y-height+9.4,'Fdo.: '+last+(',' if first else ''),87)
        if first:
            write(x+4,y-height+1.6,first.strip(),87)
    c.showPage()
    c.save()
    return buf.getvalue()


def prepare(data, plan, users, emails):
    entries=list(cells(plan,users,emails))
    if b'/ByteRange' in data:
        raise ValueError('El acta ya contiene una firma. Usa el original sin firmar.')
    try:
        reader=PdfReader(BytesIO(data))
        if reader.is_encrypted or reader.get_fields() or reader.get_num_pages()>20:
            raise ValueError('Se requiere el acta original sin campos ni protección.')
        writer=PdfWriter(reader,incremental=True)
        page=writer.pages[-1]
        if tuple(page.mediabox)!=(0,0,595,842) or page.rotation!=90 or page.cropbox!=page.mediabox:
            raise ValueError('Formato de FP distinto del modelo verificado.')
        bottom=free_area(data,len(writer.pages))
        grid=PdfReader(BytesIO(overlay(entries,bottom)))
        page.merge_transformed_page(grid.pages[0],(0,1,-1,0,595,0))
        out=BytesIO()
        writer.write(out)
        result=out.getvalue()
        if not result.startswith(data):
            raise ValueError('No se ha podido conservar el original.')
        boxes=positions(result)
        if Counter(tuple(b['name']) for b in boxes)!=Counter(tuple(tokens(n)) for _,n,_,_ in entries):
            raise ValueError('No se ha podido comprobar cada casilla de firma del PDF.')
        start=result.rindex(b'startxref')
        tag=b'\n%%PF-FP-1 %d %s\n'%(len(data),hashlib.sha256(result).hexdigest().encode())
        return result[:start]+tag+result[start:]
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('No se pudo preparar la cuadrícula de FP. Comprueba el PDF.') from exc
