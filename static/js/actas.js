'use strict';
(() => {
 const el=id=>document.getElementById(id);
 const node=(tag,text)=>{const n=document.createElement(tag); n.textContent=text; return n};
 const records=[], queue=[];
 const enabled=el('send').dataset.enabled==='1';
 const prepared=new WeakMap();
 let directory, busy=false, loading=false;
 const normalize=s=>s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
 const totalBytes=()=>records.reduce((n,r)=>n+r.file.size,0);
 const ready=r=>r.review.checked && r.group.value && (!r.comparison?.group || r.comparison.group===r.group.value) && r.selected.size && r.digest && !r.fpError;
 const label=r=>r.file.name+' · '+r.group.value+' · '+r.selected.size+' firmantes';
 async function api(url,body){
    const res=await fetch(url,body?{method:'POST',headers:{'X-CSRF-Token':csrfToken},body}:{});
    if(res.status===401) throw Error('Sesión caducada. Vuelve a acceder como administrador.');
    if(!res.headers.get('content-type')?.includes('application/json')) throw Error('No se pudo confirmar la operación.');
    const data=await res.json();
    if(!res.ok) throw Error(data.error||'Error al procesar el lote.');
    return data;
 }
 function eligible(r){
    const c=r.comparison;
    if(!r.checkedDraft||r.edited||r.pending||!r.digest||!r.selected.has(directory.director)||
       r.group.value!==prepared.get(r.file)||r.fpError||r.review.disabled)return false;
    if(c.fp)return c.group===r.group.value;
    return c.named&&c.teaching&&c.emails.length===r.selected.size&&c.emails.every(e=>r.selected.has(e));
 }
 function bulkSummary(){
    const panel=el('batchReview');
    if(!panel)return;
    const draftRows=records.filter(r=>prepared.has(r.file));
    panel.hidden=busy||loading||!draftRows.length;
    if(panel.hidden)return;
    const candidates=draftRows.filter(r=>!ready(r)&&eligible(r));
    const individual=records.filter(r=>!ready(r)&&!eligible(r));
    const button=el('reviewBatch');
    button.disabled=!candidates.length;
    button.textContent=candidates.length?'Marcar '+candidates.length+' como revisadas':'Sin actas para revisión conjunta';
    const people=new Set(draftRows.flatMap(r=>[...r.selected]));
    const signatures=draftRows.reduce((n,r)=>n+r.selected.size,0);
    el('batchTotals').textContent=draftRows.length+' actas del borrador · '+people.size+' firmantes · '+signatures+' firmas';
    el('individual').textContent=individual.length?'Revisión individual pendiente · '+individual.map(r=>r.file.name).join(', '):'';
    const details=new Map();
    for(const r of draftRows){
       const c=r.comparison;
       for(const note of [...(c?.extra||[]),...Object.values(c?.notes||{})]){
          if(!details.has(note))details.set(note,new Set());
          details.get(note).add(r.group.value);
       }
    }
    el('batchNotes').hidden=!details.size;
    el('noteList').replaceChildren(...Array.from(details,([note,groups])=>node('li',note+' · '+[...groups].join(', '))));
 }
 if(el('reviewBatch'))el('reviewBatch').onclick=()=>{
    if(busy||loading)return;
    for(const r of records){
       if(!ready(r)&&eligible(r)){
          r.review.checked=true;
          r.root.open=false;
          r.state(false);
       }
    }
    update();
    el('progress').textContent='Revisión actualizada solo en esta pantalla. No se ha enviado nada.';
 };
 function update(){
    bulkSummary();
    const reviewed=records.filter(ready).length;
    el('summary').textContent=reviewed+' de '+records.length+' actas revisadas';
    if(el('draft'))el('draft').disabled=busy||loading||records.length>0;
    el('send').disabled=!enabled||loading||busy||!reviewed||reviewed!==records.length;
    el('next').disabled=reviewed===records.length;
 }
 function next(){
    const r=records.find(r=>!ready(r));
    if(r){r.root.open=true;r.root.scrollIntoView({block:'start'});}
 }
 function create(file){
    const root=el('row').content.firstElementChild.cloneNode(true);
    const q=s=>root.querySelector(s), group=q('.group'), review=q('.review input');
    const r={file,root,group,review,selected:new Set(),digest:null};
    const url=URL.createObjectURL(file);
    q('.filename').textContent=file.name;
    q('.view').href=url;
    q('.state').textContent='Analizando…';
    group.disabled=true;
    q('.remove').onclick=()=>{
        clearPreview();records.splice(records.indexOf(r),1);root.remove();URL.revokeObjectURL(url);update();
    };
    r.state=state;
    function state(refresh=true){
        const count=r.selected.size;
        review.disabled=!count||!!r.fpError;
        q('.number').textContent=count+' firmantes seleccionados';
        q('.state').textContent=group.value?group.value+' · '+count+(review.checked?' · Revisada':' · Por revisar'):'Falta el grupo';
        root.classList.toggle('ready',review.checked);
        if(refresh)update();
    }
    const fpView=q('.fpview'), build=q('.fpbuild'), status=q('.fpstatus');
    function clearPreview(){
        r.revision=(r.revision||0)+1;
        if(r.preview) URL.revokeObjectURL(r.preview);
        r.preview=null;
        q('.fpopen').hidden=q('.fpdownload').hidden=true;
        status.textContent='';
    }
    build.onclick=async()=>{
        const revision=r.revision, form=new FormData();
        form.set('file',file); form.set('digest',r.digest);
        form.set('group',group.value);form.set('version',directory.version);
        r.selected.forEach(email=>form.append('email',email));
        build.disabled=true;status.textContent='Comprobando las casillas…';
        try{
            const res=await fetch('/api/actas/fp',{method:'POST',headers:{'X-CSRF-Token':csrfToken},body:form});
            if(!res.ok)throw Error((await res.json()).error||'No se pudo preparar la copia.');
            const blob=await res.blob();
            if(revision!==r.revision)return;
            clearPreview();
            r.preview=URL.createObjectURL(blob);
            q('.fpopen').href=q('.fpdownload').href=r.preview;
            q('.fpdownload').download=group.value+'_FP.pdf';
            q('.fpopen').hidden=q('.fpdownload').hidden=false;
            status.textContent='Copia preparada. Sin enviar.';
        }catch(e){if(revision===r.revision)status.textContent=e.message}
        finally{build.disabled=!!r.fpError}
    };
    function compare(){
        const box=q('.comparison'), d=r.comparison;
        box.replaceChildren();
        clearPreview();
        fpView.hidden=true;
        r.fpError=false;
        if(!d||!group.value)return;
        if(d.group && d.group!==group.value){
            box.append(node('strong','El grupo del PDF es '+d.group+'. Selecciona ese grupo para aplicar sus reglas de firma.'));
            return;
        }
        if(d.fp){
            const fp=d.fp;
            fpView.hidden=false;
            const modules=new Set([...r.selected].flatMap(e=>Object.keys(fp.modules[e]||{})));
            const missing=fp.codes.filter(code=>!modules.has(code));
            const invalid=[...r.selected].some(e=>e!==fp.director && !fp.modules[e]);
            const required=Object.keys(fp.modules).filter(e=>!Object.keys(fp.modules[e]).length || e===fp.tutor);
            const absent=required.some(e=>!r.selected.has(e));
            r.fpError=invalid||absent||!!missing.length;
            build.disabled=r.fpError;
            box.append(node('strong','FP · '+fp.codes.length+' módulos · Una firma por persona'));
            box.append(node('p','La tutoría y Dirección ocupan la primera columna. La copia conserva las páginas originales y añade las casillas al final.'));
            if(missing.length)box.append(node('p','Módulos sin firmante · '+missing.join(', ')));
            if(absent||invalid)box.append(node('p','Comprueba la tutoría, los tutores duales y los docentes asignados a este grupo.'));
            return;
        }
        const people=directory.users;
        const limited=r.pending && d.named && !d.teaching;
        const team=people.filter(u=>(limited?u.tutors:u.groups).includes(group.value)||u.email===directory.director);
        const printed=new Set(d.emails);
        const line=(title,names)=>{
            if(names.length)box.append(node('p',title+' · '+names.join(' / ')));
        };
        if(!d.named || (!d.teaching && !r.pending)){
            box.append(node('strong','Sin listado de profesores legible en las casillas'));
            box.append(node('p','Se propone el equipo del directorio. Revisa las materias y las sustituciones manualmente. Sin una casilla identificada por nombre, AutoFirma no podrá colocar la firma desde este lote.'));
            return;
        }
        const same=team.filter(u=>printed.has(u.email));
        const teamSet=new Set(team.map(u=>u.email));
        const onlyPdf=people.filter(u=>printed.has(u.email)&&!teamSet.has(u.email));
        const onlyTeam=team.filter(u=>!printed.has(u.email));
        box.append(node('strong','Acta y directorio · '+same.length+' de '+team.length+' con firma prevista, incluida Dirección'));
        for(const u of people){
            if(d.notes?.[u.email])box.append(node('p',u.nombre+' · '+d.notes[u.email]+(r.selected.has(u.email)?'':' · Sin seleccionar')));
        }
        line('Solo en el acta',onlyPdf.map(u=>u.nombre).concat(d.extra));
        line('Solo en el equipo propuesto',onlyTeam.map(u=>u.nombre));
        if(r.pending && !d.teaching)box.append(node('p','Solo se comparan tutoría y dirección porque son las únicas casillas con nombre detectadas. Revisa la selección antes de enviar.'));
        const missing=people.filter(u=>r.selected.has(u.email)&&!printed.has(u.email));
        const skipped=people.filter(u=>!r.selected.has(u.email)&&printed.has(u.email));
        if(missing.length||skipped.length||d.extra.length){
            box.append(node('p','Selección actual · '+missing.length+' sin asignación de firma y '+skipped.length+' docentes activos del PDF sin seleccionar.'));
        }
        if((missing.length||skipped.length)&&printed.has(directory.director)&&printed.size>1){
            const use=node('button','Seleccionar los '+printed.size+' firmantes previstos para el acta');
            use.type='button';
            use.className='quick';
            use.onclick=()=>{
                q('.members').replaceChildren();r.selected.clear();
                people.filter(u=>printed.has(u.email)).forEach(member);
                search.value='';q('.suggestions').replaceChildren();edit();
            };
            box.append(use);
        }
    }

    function edit(){
        if(r.checkedDraft)r.edited=true;
        review.checked=false;compare();state();
    }
    function member(u){
        const line=node('label',''), box=document.createElement('input');
        box.type='checkbox';box.checked=true;
        const isDirector=u.email===directory.director;
        box.disabled=isDirector;
        const role=isDirector?' · Dirección (obligatorio)':u.tutors.includes(group.value)?' · Tutoría':'';
        line.append(box,' '+u.nombre+role,node('small',u.email));
        const modules=r.comparison?.fp?.modules[u.email];
        if(modules){
            const details=Object.entries(modules).map(([k,v])=>k+' · '+v);
            line.append(node('small',details.length?details.join(' / '):'Tutoría dual · TFPD'));
        }
        const container=q('.members');
        if(isDirector) line.className='director';
        container.insertBefore(line,container.querySelector('.director'));
        r.selected.add(u.email);
        box.onchange=()=>{if(box.checked)r.selected.add(u.email);else r.selected.delete(u.email);edit()};
    }
    const search=q('input[type=search]');
    function reset(){
        search.value='';q('.suggestions').replaceChildren();q('.members').replaceChildren();
        r.selected.clear();
        q('section').hidden=!group.value;
        if(group.value){
            const tutorsOnly=r.pending && r.comparison?.named && !r.comparison.teaching;
            directory.users.filter(u=>u.email!==directory.director && (tutorsOnly?u.tutors:u.groups).includes(group.value)).forEach(member);
            member(directory.users.find(u=>u.email===directory.director));
        }
        edit();
    }
    group.onchange=reset;q('.reset').onclick=reset;
    review.onchange=()=>{if(!review.checked)r.edited=true;state();if(ready(r)){root.open=false;next()}};
    search.oninput=()=>{
        const term=normalize(search.value.trim());
        const results=q('.suggestions');results.replaceChildren();
        if(term.length<2)return;
        const matches=directory.users.filter(u=>normalize(u.nombre+' '+u.email).includes(term)&&!r.selected.has(u.email)).slice(0,8);
        if(!matches.length)results.textContent='Sin resultados nuevos.';
        for(const u of matches){
            const button=node('button','+ '+u.nombre+' · '+u.email);
            button.onclick=()=>{
                const old=[...q('.members').children].find(l=>l.querySelector('small').textContent===u.email);
                if(old){old.querySelector('input').checked=true;r.selected.add(u.email)}else member(u);
                search.value='';results.replaceChildren();edit();
            };
            results.append(button);
        }
    };
    r.analyze=async()=>{
        try{
            if(!/\.pdf$/i.test(file.name)||file.size>16*1024*1024)throw Error('Selecciona un PDF de hasta 16 MB.');
            const form=new FormData();form.append('file',file);
            const d=await api('/api/actas',form);
            if(!records.includes(r))return;
            if(records.some(x=>x.digest===d.digest)) throw Error('Este PDF ya está en el lote. Quita la copia.');
            r.comparison=d.comparison;r.pending=d.pendientes;r.digest=d.digest;
            const candidates=[...new Set([...d.filename,...d.content])];
            for(const g of directory.groups)group.add(new Option(g,g));
            group.disabled=false;
            const source='Nombre: '+(d.filename.join(', ')||'sin código')+' · PDF: '+(d.content.join(', ')||(d.readable?'sin código':'sin texto extraíble'));
            q('.source').textContent=source+(candidates.length>1?' · Hay varios grupos. Comprueba el PDF y elige uno.':!candidates.length?' · Asigna el grupo manualmente.':'');
            if(d.pendientes){
                q('.source').classList.add('alert');
                q('.source').textContent+=' · Acta de pendientes. Comprueba los firmantes impresos antes de incluir a todo el equipo.';
            }
            const expected=prepared.get(file);
            if(expected){
                if(!candidates.includes(expected)|| (d.comparison.group && d.comparison.group!==expected))
                    throw Error('El grupo no coincide con el borrador.');
                group.value=expected;
                group.disabled=true;
                q('.source').textContent='Borrador · '+expected;
            }else if(d.comparison.fp){
                group.value=d.comparison.group;group.disabled=true;
                q('.source').textContent='FP · Grupo del PDF · '+group.value+' · Curso 2026-2027';
            }else if(candidates.length===1)group.value=candidates[0];
            reset();
            r.checkedDraft=Boolean(expected);
        }catch(e){
            q('.state').textContent='Requiere atención';q('.source').textContent=e.message;
        }
    };
    records.push(r);queue.push(r);el('items').append(root);
 }
 async function add(files){
    if(busy||!directory)return;
    const batch=Array.from(files);
    if(totalBytes()+batch.reduce((n,f)=>n+f.size,0)>240*1024*1024){alert('Superas 240 MB. Divide el envío en lotes.');return}
    batch.forEach(create);update();
    if(loading)return;
    loading=true;
    while(queue.length){const r=queue.shift();if(records.includes(r))await r.analyze()}
    loading=false;update();
 }
 if(el('draft'))el('draft').onclick=async()=>{
    if(records.length||busy||loading)return;
    const draft=JSON.parse(el('draft-data').textContent);
    const status=el('progress');
    busy=true;el('work').disabled=true;
    try{
       if(directory.version!==draft.version)throw Error('El profesorado ha cambiado. Revisa el borrador.');
       const files=[];
       for(const [i,item] of draft.files.entries()){
          status.textContent='Abriendo acta '+(i+1)+' de '+draft.files.length;
          const res=await fetch('/api/actas/borrador/'+i,{cache:'no-store'});
          if(!res.ok||res.headers.get('content-type')!=='application/pdf')throw Error('No se pudo abrir '+item.name);
          const file=new File([await res.blob()],item.name,{type:'application/pdf'});
          prepared.set(file,item.group);
          files.push(file);
       }
       busy=false;
       status.textContent='Comprobando grupos y firmantes…';
       await add(files);
       const ok=records.filter(r=>r.digest&&r.group.value&&r.selected.size).length;
       status.textContent=ok+' de '+files.length+' actas cargadas con firmantes.';
    }catch(e){status.textContent=e.message}
    finally{busy=false;el('work').disabled=false;update()}
 };
 const drop=el('drop');
 el('files').onchange=e=>{add(e.target.files);e.target.value=''};
 drop.onkeydown=e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();el('files').click()}};
 drop.ondragover=e=>{e.preventDefault();drop.classList.add('hover')};
 drop.ondragleave=()=>drop.classList.remove('hover');
 drop.ondrop=e=>{e.preventDefault();drop.classList.remove('hover');add(e.dataTransfer.files)};
 el('next').onclick=next;
 el('send').onclick=()=>{
    if(!records.every(ready))return;
    const people=new Set(records.flatMap(r=>[...r.selected]));
    el('finalCount').textContent=records.length+' actas para '+people.size+' docentes distintos.';
    el('recap').replaceChildren(...records.map(r=>node('p',label(r))));
    el('confirmBatch').showModal();
 };
 el('back').onclick=()=>el('confirmBatch').close();
 const msg=el('message');
 el('commit').onclick=async()=>{
    if(!enabled||busy||!records.length||!records.every(ready))return;
    el('confirmBatch').close();busy=true;el('work').disabled=true;
    const form=new FormData();
    form.set('version',directory.version);
    form.set('items',JSON.stringify(records.map(r=>({digest:r.digest,fpVersion:r.comparison?.fp?.version,group:r.group.value,emails:[...r.selected],reviewed:r.review.checked}))));
    records.forEach(r=>form.append('file',r.file));
    msg.textContent='Guardando actas y enviando avisos. Mantén abierta esta página…';
    msg.scrollIntoView();
    try{
       const d=await api('/api/actas/enviar',form);
       el('work').hidden=true;
       msg.textContent=d.count+' actas guardadas · '+(d.people-d.failures.length)+' avisos enviados.'+(d.failures.length?'\nAvisos fallidos: '+d.failures.join(', '):'');
       const link=node('a',' Ver seguimiento');link.href='/dashboard';
       const again=node('a',' Preparar otro lote');again.href='/actas';
       msg.append(link,' · ',again);records.length=0;
    }catch(e){
       msg.textContent=e.message+' Comprueba Seguimiento antes de repetir el envío.';
       busy=false;el('work').disabled=false;update();
    }
 };
 window.addEventListener('beforeunload',e=>{if(records.length){e.preventDefault();e.returnValue=''}});
 api('/api/actas').then(data=>{
    directory=data;el('work').disabled=false;el('local').hidden=!data.local;
    msg.textContent='';update();
 }).catch(e=>{msg.textContent=e.message});
})();
