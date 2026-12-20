document.addEventListener('DOMContentLoaded', async () => {
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
    let allUsers = [];
    const usersByEmail = new Map();
    const groupsIndex = new Map();
    const selectedUsers = new Set();
    const selectedGroups = new Set();
    const excluded = new Set();
    let selectedFile = null;
    let usersLoaded = false;
    
    const dropZone = document.getElementById('drop-zone');
    const fileInput = document.getElementById('file-input');
    const groupSearch = document.getElementById('group-search');
    const userSearch = document.getElementById('user-search');
    const selectedContainer = document.getElementById('selected-users');
    const selectedGroupsContainer = document.getElementById('selected-groups');
    const recipientSummary = document.getElementById('recipient-summary');
    const btnSend = document.getElementById('btn-send');
    const feedback = document.getElementById('upload-feedback');

    function setFeedback(message, type = 'error') {
        feedback.textContent = message;
        feedback.className = `feedback ${type}`;
        feedback.style.display = 'block';
    }

    function clearFeedback() {
        feedback.textContent = '';
        feedback.className = 'feedback';
        feedback.style.display = 'none';
    }

    try {
        const response = await fetch('/api/users');
        if (response.status === 401) {
            window.location.href = '/admin/login?next=/';
            return;
        }
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || 'No se pudo cargar el directorio de usuarios');
        }
        allUsers = data;
        allUsers.forEach((user) => {
            usersByEmail.set(user.email, user);
            (user.groups || []).forEach((group) => {
                const entry = groupsIndex.get(group) || [];
                entry.push(user.email);
                groupsIndex.set(group, entry);
            });
        });
        const byId = id => document.getElementById(id);
        const teams = [...groupsIndex.keys()].sort();
        for (const team of teams) byId('team').add(new Option(team+' ('+groupsIndex.get(team).length+')',team));
        const departments = [...new Set(data.flatMap(u=>u.departments))].sort();
        for (const dep of departments) {
            const key='Departamento · '+dep;
            const members=data.filter(u=>u.departments.includes(dep)).map(u=>u.email);
            groupsIndex.set(key,members);
            byId('dept').add(new Option(dep+' ('+members.length+')',key));
        }
        for(const [id,key,members] of [['all','Claustro',data],['tutors','Tutores',data.filter(u=>u.tutors.length)]]) {
            groupsIndex.set(key,members.map(u=>u.email));
            byId(id).textContent=key+' ('+members.length+')';
            byId(id).disabled=!members.length;
            byId(id).onclick=()=>addGroup(key);
        }
        for(const id of ['team','dept']) byId(id).onchange=e=>{
            if(e.target.value) addGroup(e.target.value);
            e.target.value='';
        };
        byId('clear').onclick=()=>{selectedGroups.clear();selectedUsers.clear();excluded.clear();renderSelections()};
        usersLoaded = true;
        renderRecipientSummary();
    } catch (e) {
        console.error('Error cargando usuarios:', e);
        setFeedback(e.message || 'No se pudo cargar el directorio de usuarios');
    }

    // --- Lógica de Subida de Archivos ---
    dropZone.onclick = () => fileInput.click();

    fileInput.onchange = (e) => handleFiles(e.target.files);

    dropZone.ondragover = (e) => {
        e.preventDefault();
        dropZone.style.borderColor = 'var(--primary)';
        dropZone.style.background = 'rgba(37, 99, 235, 0.05)';
    };

    dropZone.ondragleave = () => {
        dropZone.style.borderColor = '#cbd5e1';
        dropZone.style.background = 'transparent';
    };

    dropZone.ondrop = (e) => {
        e.preventDefault();
        dropZone.style.borderColor = '#cbd5e1';
        dropZone.style.background = 'transparent';
        handleFiles(e.dataTransfer.files);
    };

    function handleFiles(files) {
        if (files.length === 0) return;
        clearFeedback();
        const file = files[0];
        if (file.type !== 'application/pdf') {
            setFeedback('Por favor, sube solo archivos PDF.');
            return;
        }
        if (file.size > 16 * 1024 * 1024) {
            setFeedback('El PDF supera el límite de 16MB.');
            return;
        }
        selectedFile = file;
        const p = dropZone.querySelector('p:nth-of-type(1)');
        p.textContent = `Archivo seleccionado: ${file.name}`;
        dropZone.style.borderColor = '#22c55e';
        setFeedback('Archivo preparado para enviar.', 'success');
    }

    // Gestión de búsqueda
    const groupResultsContainer = document.createElement('div');
    groupResultsContainer.className = 'search-results';
    groupSearch.parentNode.insertBefore(groupResultsContainer, userSearch);

    const resultsContainer = document.createElement('div');
    resultsContainer.className = 'search-results';
    userSearch.parentNode.appendChild(resultsContainer);

    groupSearch.addEventListener('input', (e) => {
        clearFeedback();
        const query = e.target.value.toLowerCase();
        groupResultsContainer.innerHTML = '';
        if (query.length < 2) return;
        if (!usersLoaded) {
            setFeedback('El directorio de usuarios no está disponible todavía.');
            return;
        }

        [...groupsIndex.keys()]
            .filter((group) => group.toLowerCase().includes(query))
            .sort()
            .slice(0, 8)
            .forEach((group) => {
                const div = document.createElement('div');
                div.className = 'search-item';
                div.textContent = `${group} (${(groupsIndex.get(group) || []).length} profesores)`;
                div.onclick = () => addGroup(group);
                groupResultsContainer.appendChild(div);
            });
    });

    userSearch.addEventListener('input', (e) => {
        clearFeedback();
        const query = e.target.value.toLowerCase();
        resultsContainer.innerHTML = '';
        if (query.length < 2) return;
        if (!usersLoaded) {
            setFeedback('El directorio de usuarios no está disponible todavía.');
            return;
        }

        const filtered = allUsers.filter(u => 
            u.nombre.toLowerCase().includes(query) || 
            u.email.toLowerCase().includes(query)
        ).slice(0, 5);

        filtered.forEach(user => {
            const div = document.createElement('div');
            div.className = 'search-item';
            div.textContent = `${user.nombre} (${user.email})`;
            div.onclick = () => addUser(user);
            resultsContainer.appendChild(div);
        });
    });

    btnSend.onclick = async () => {
        clearFeedback();
        if (!usersLoaded) {
            setFeedback('No se puede enviar mientras el directorio de usuarios no esté cargado.');
            return;
        }
        if (!selectedFile) {
            setFeedback('Por favor, selecciona un archivo PDF.');
            return;
        }
        if (selectedUsers.size === 0) {
            const recipients = getRecipients();
            if (recipients.length === 0) {
                setFeedback('Por favor, selecciona al menos un firmante o un grupo.');
                return;
            }
        }

        const recipients = getRecipients();
        if (recipients.length === 0) {
            setFeedback('Por favor, selecciona al menos un firmante o un grupo.');
            return;
        }

        if (!confirm('¿Enviar '+selectedFile.name+' a '+recipients.length+' firmantes?')) return;
        const formData = new FormData();
        formData.append('file', selectedFile);
        formData.append('users', JSON.stringify(recipients));

        btnSend.disabled = true;
        btnSend.textContent = 'Enviando...';
        btnSend.style.opacity = '0.7';

        try {
            const response = await fetch('/api/upload', {
                method: 'POST',
                headers: { 'X-CSRF-Token': csrfToken },
                body: formData
            });
            if (response.status === 401) {
                window.location.href = '/admin/login?next=/';
                return;
            }
            const result = await response.json();
            if (result.status === 'success') {
                if (result.warning) {
                    setFeedback(result.warning, 'warning');
                    window.setTimeout(() => location.reload(), 1600);
                } else {
                    setFeedback('El documento se ha enviado a Portafirmas.', 'success');
                    window.setTimeout(() => location.reload(), 900);
                }
            } else {
                setFeedback(result.error || 'No se pudo enviar el documento.');
            }
        } catch (e) {
            setFeedback('Error de conexión con el servidor.');
        } finally {
            btnSend.disabled = false;
            btnSend.textContent = 'Enviar a Portafirmas';
            btnSend.style.opacity = '1';
        }
    };

    function addUser(user) {
        if (selectedUsers.has(user.email)) return;
        excluded.delete(user.email);
        selectedUsers.add(user.email);
        userSearch.value = '';
        resultsContainer.innerHTML = '';
        renderSelections();
    }

    function addGroup(group) {
        if (selectedGroups.has(group)) return;
        selectedGroups.add(group);
        groupSearch.value = '';
        groupResultsContainer.innerHTML = '';
        renderSelections();
    }

    function removeUser(email) {
        selectedUsers.delete(email);
        if ([...selectedGroups].some(key=>groupsIndex.get(key).includes(email))) excluded.add(email);
        renderSelections();
    }

    function removeGroup(group) {
        selectedGroups.delete(group);
        for (const mail of excluded) {
            if (![...selectedGroups].some(key=>groupsIndex.get(key).includes(mail))) excluded.delete(mail);
        }
        renderSelections();
    }

    function getRecipients() {
        const emails = new Set(selectedUsers);
        selectedGroups.forEach((group) => {
            (groupsIndex.get(group) || []).forEach((email) => emails.add(email));
        });
        return [...emails].filter(email=>!excluded.has(email))
            .map((email) => usersByEmail.get(email))
            .filter(Boolean)
            .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'));
    }

    function renderRecipientSummary() {
        const recipients = getRecipients();
        recipientSummary.textContent = recipients.length === 0
            ? 'No hay firmantes seleccionados todavía.'
            : `${recipients.length} firmantes en total.${excluded.size ? " Excluidos manualmente: "+excluded.size : ""}`;
    }

    function renderSelections() {
        selectedGroupsContainer.innerHTML = '';
        [...selectedGroups].sort().forEach((group) => {
            const badge = document.createElement('div');
            badge.className = 'group-badge';
            badge.textContent=group;
            const x=document.createElement('button');
            x.textContent='×'; x.ariaLabel='Quitar '+group;
            x.onclick=()=>removeGroup(group);
            badge.append(x);
            selectedGroupsContainer.appendChild(badge);
        });

        selectedContainer.innerHTML = '';
        getRecipients().forEach((user) => {
            const badge=document.createElement('div');
            badge.className='user-badge';
            badge.textContent=user.nombre;
            badge.title=user.email;
            const x=document.createElement('button');
            x.textContent='×';x.ariaLabel='Quitar '+user.nombre;
            x.onclick=()=>removeUser(user.email);
            badge.append(x);
            selectedContainer.appendChild(badge);
        });
        renderRecipientSummary();
    }

    // Estilos dinámicos para el buscador y badges
    const style = document.createElement('style');
    style.textContent = `
        .search-results {
            background: white; border-radius: 12px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.1);
            position: absolute; width: calc(100% - 4rem); z-index: 10; margin-top: 5px;
        }
        .search-item { padding: 0.75rem 1rem; cursor: pointer; transition: background 0.2s; }
        .search-item:hover { background: #f1f5f9; }
        .user-badge {
            background: #dbeafe; color: #1e40af; padding: 0.25rem 0.75rem;
            border-radius: 9999px; font-size: 0.875rem; font-weight: 500;
            display: flex; align-items: center; border: 1px solid #bfdbfe;
            margin-bottom: 5px;
        }
        .user-badge-group {
            background: #eff6ff;
            color: #1d4ed8;
        }
        .group-badge {
            background: #ecfccb; color: #3f6212; padding: 0.25rem 0.75rem;
            border-radius: 9999px; font-size: 0.875rem; font-weight: 600;
            display: flex; align-items: center; border: 1px solid #bef264;
            margin-bottom: 5px;
        }
    `;
    document.head.appendChild(style);
});
