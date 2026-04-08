document.addEventListener('DOMContentLoaded', async () => {
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
    let allUsers = [];
    const selectedUsers = new Set();
    let selectedFile = null;
    let usersLoaded = false;
    
    const dropZone = document.getElementById('drop-zone');
    const fileInput = document.getElementById('file-input');
    const userSearch = document.getElementById('user-search');
    const selectedContainer = document.getElementById('selected-users');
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
        usersLoaded = true;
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
        p.innerHTML = `<strong>Archivo seleccionado:</strong> ${file.name}`;
        dropZone.style.borderColor = '#22c55e';
        setFeedback('Archivo preparado para enviar.', 'success');
    }

    // Gestión de búsqueda
    const resultsContainer = document.createElement('div');
    resultsContainer.className = 'search-results';
    userSearch.parentNode.appendChild(resultsContainer);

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
            setFeedback('Por favor, selecciona al menos un firmante.');
            return;
        }

        const formData = new FormData();
        formData.append('file', selectedFile);
        
        const recipients = allUsers.filter(u => selectedUsers.has(u.email));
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
        selectedUsers.add(user.email);
        
        const badge = document.createElement('div');
        badge.className = 'user-badge';
        badge.innerHTML = `
            ${user.nombre}
            <span onclick="this.parentElement.remove(); selectedUsers.delete('${user.email}')" style="cursor:pointer; margin-left:8px">×</span>
        `;
        selectedContainer.appendChild(badge);
        userSearch.value = '';
        resultsContainer.innerHTML = '';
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
    `;
    document.head.appendChild(style);
});
