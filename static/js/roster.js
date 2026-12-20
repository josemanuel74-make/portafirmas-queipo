(() => {
 const el = id => document.getElementById(id);
 const form = el('profile'), modal = el('editor');
 let users=[], version, operation;
 const norm = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const node = (tag,text) => {const e=document.createElement(tag);e.textContent=text;return e};
 let schedules;
 const days=['Lunes','Martes','Miércoles','Jueves','Viernes'];
 function compare(a,b){
    const first=schedules[a.email],second=schedules[b.email];
    const common=first.filter(c=>second.includes(c));
    return {a,b,common,first,second,exact:common.length===first.length && common.length===second.length};
 }
 function displayPair(pair,expanded=false){
    const {a,b,common,first,second,exact}=pair;
    const details=node('details','');
    details.open=expanded;
    const title=node('summary',a.nombre+'  /  '+b.nombre+' · '+(exact?common.length+' bloques idénticos':common.length+' comunes de '+first.length+' y '+second.length));
    details.append(title);
    const actions=node('div',''); actions.className='tools';
    if(a.active && b.active){
        for(const [owner,sub] of [[a,b],[b,a]]){
            if(users.some(u=>u.cover===owner.email)) continue;
            const button=node('button','Sustituye '+sub.nombre);
            button.onclick=()=>{
                open('cover',owner,'Sustituir');
                form.elements.cover.value=sub.email;
            };
            actions.append(button);
        }
    }else actions.append(node('p','Hay una baja o sustitución registrada. Consulta las fichas.'));
    details.append(actions);
    const table=node('table',''),head=table.insertRow();
    for(const text of ['Día y hora',a.nombre,b.nombre]) head.append(node('th',text));
    const slots=new Map();
    for(const [i,arr] of [first,second].entries()) for(const serialized of arr){
        const [day,hour,text]=JSON.parse(serialized);
        const key=day+' · '+hour;
        if(!slots.has(key)) slots.set(key,{day,hour,cols:[[],[]]});
        slots.get(key).cols[i].push(text);
    }
    const ordered=[...slots].sort(([,x],[,y])=>days.indexOf(x.day)-days.indexOf(y.day)||x.hour.localeCompare(y.hour,'es',{numeric:true}));
    for(const [key,{cols}] of ordered){
        const row=table.insertRow();
        const values=cols.map(v=>v.sort().join(' / ')||'—');
        if(values[0]!==values[1]) row.className='different';
        for(const value of [key,...values]) row.insertCell().textContent=value;
    }
    details.append(table);
    return details;
 }
 function prepareSchedules(){
    const available=users.filter(u=>schedules[u.email]?.length);
    const matches=[];
    available.forEach((a,i)=>{
       for(const b of available.slice(i+1)){
           const pair=compare(a,b);
           if(pair.exact) matches.push(pair);
       }
    });
    el('scheduleCount').textContent=matches.length+' parejas con horario idéntico';
    el('matches').replaceChildren(...matches.map(pair=>displayPair(pair)));
    const selectors=['left','right'].map(id=>el(id));
    for(const field of selectors){
        const prev=field.value;
        field.replaceChildren(new Option('Elige docente',''),...available.map(u=>new Option(u.nombre,u.email)));
        field.value=prev;
        field.onchange=()=>{
            const [a,b]=selectors.map(f=>available.find(u=>u.email===f.value));
            el('comparison').replaceChildren();
            if(a&&b&&a!==b) el('comparison').append(displayPair(compare(a,b),true));
        };
    }
    selectors[0].onchange();
 }
 el('scheduleBox').ontoggle=async()=>{
    if(!el('scheduleBox').open || schedules) return;
    try{
       const r=await fetch('/api/horarios');
       if(!r.ok) throw Error('Vuelve a iniciar sesión para consultar los horarios.');
       schedules=await r.json();
       for(const mail in schedules) schedules[mail]=schedules[mail].map(c=>JSON.stringify(c));
       prepareSchedules();
    }catch(error){el('scheduleCount').textContent=error.message}
 };

 function show(){
    const q=norm(el('search').value), filter=el('filter').value;
    const visible=users.filter(u=>{
        const state={'Activos':u.active,'Tutores':u.active && u.tutors.length,'Bajas':!u.active && !u.cover,
          'Sustituciones':u.cover || users.some(v=>v.cover===u.email),'Sin departamento':!u.department};
        return (!el('unit').value || u.groups.includes(el('unit').value)) && (!filter || state[filter]) && (!el('department').value || u.department===el('department').value)
          && norm([u.nombre,u.email,...u.groups].join(' ')).includes(q);
    });
    el('notice').textContent=visible.length+' fichas · '+users.length+' en total';
    el('people').replaceChildren();
    for(const u of visible){
        const row=node('div',''), info=node('div','');
        row.className='person';
        const cover=users.find(v=>v.email===u.cover);
        const roles=users.filter(v=>v.cover===u.email).map(v=>'Sustituye a '+v.nombre);
        info.append(node('b',u.nombre),node('small',u.email),node('small',[u.department||'Sin departamento',u.groups.join(', '),u.tutors.length?'Tutoría de '+u.tutors.join(', '):'',...roles].filter(Boolean).join(' · ')));
        row.append(info);
        if(!u.active) row.append(node('strong',cover?'Sustituye: '+cover.nombre:'Baja'));
        const actions={edit:'Editar'};
        if(!u.active) actions.restore=cover?'Finalizar sustitución':'Reactivar';
        else if(!roles.length) Object.assign(actions,{cover:'Sustituir',disable:'Dar de baja'});
        for(const [action,label] of Object.entries(actions)){
            const b=node('button',label);
            b.onclick=()=>open(action,u,label);
            row.append(b);
        }
        el('people').append(row);
    }
 }
 function open(action,u={},label='Alta de docente'){
    operation=action;
    const editing=['add','edit'].includes(action);
    el('heading').textContent=label+(u.nombre?' · '+u.nombre:'');
    el('fields').hidden=!editing;
    for(const input of el('fields').querySelectorAll('input')){
        input.disabled=!editing;
        input.value=Array.isArray(u[input.name])?u[input.name].join(', '):u[input.name]||'';
    }
    form.elements.email.readOnly=action!=='add';
    el('replacement').hidden=action!=='cover';
    const select=form.elements.cover;
    select.replaceChildren(new Option('Selecciona un docente',''),...users.filter(v=>v.active && v!==u).map(v=>new Option(v.nombre,v.email)));
    select.required=action==='cover';
    el('explain').textContent=editing?'':(action==='cover'?'El sustituto asumirá los grupos, tutorías y departamento del titular. Si aún no figura, dale de alta primero. ':action==='disable'?'Se bloqueará el acceso a la bandeja. ':'Se recuperarán las asignaciones propias. ')+'Los documentos enviados conservarán sus firmantes originales.';
    el('failure').textContent='';
    modal.showModal();
 }
 async function load(data){
    const res=await fetch('/api/profesorado',data?{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf-token]').content},body:JSON.stringify(data)}:{});
    if(res.status===401){location.href='/admin/login?next=/profesorado';return}
    const result=await res.json();
    if(!res.ok) throw Error(result.error||'No se pudo guardar');
    version=result.version;
    users=result.users.sort((a,b)=>a.nombre.localeCompare(b.nombre,'es'));
    if(schedules) prepareSchedules();
    const deps=[...new Set(users.map(u=>u.department).filter(Boolean))].sort();
    const groups=[...new Set(users.flatMap(u=>u.groups))].sort();
    el('unit').replaceChildren(new Option('Todos los grupos',''),...groups.map(g=>new Option(g,g)));
    el('deps').replaceChildren(...deps.map(d=>new Option(d,d)));
    el('department').replaceChildren(new Option('Todos los departamentos',''),...deps.map(d=>new Option(d,d)));
    const active=users.filter(u=>u.active);
    el('metrics').innerHTML=[[active.length,'Activos'],[active.filter(u=>u.tutors.length).length,'Tutores activos'],[deps.length,'Departamentos'],[users.filter(u=>u.cover).length,'Sustituciones']].map(([n,t])=>'<div><b>'+n+'</b>'+t+'</div>').join('');
    show();
 }
 form.onsubmit=async e=>{
    e.preventDefault();
    el('save').disabled=true;
    try{
        await load({...Object.fromEntries(new FormData(form)),email:form.elements.email.value,action:operation,version});
        modal.close();el('filter').value='';el('search').value=form.elements.email.value;show();
        el('notice').textContent='Cambios guardados · Borra la búsqueda para ver todo el listado.';
    }catch(error){el('failure').textContent=error.message}
    finally{el('save').disabled=false}
 };
 el('new').onclick=()=>open('add');
 el('cancel').onclick=()=>modal.close();
 for(const id of ['search','department','filter','unit']) el(id).oninput=show;
 load().catch(e=>el('notice').textContent=e.message);
})();
