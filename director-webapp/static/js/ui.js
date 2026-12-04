//Function interacting with the webUI itself.
function updateWebUI(port,psk,uniqueId, is_selected){

    const speakerName = `Speaker ${port-9000}`
    const tableBody = document.getElementById('credentials-table-body');
    const row = document.createElement('tr');
    row.id = `row-${uniqueId}`;
    row.innerHTML = `
        <td><strong>${speakerName}</strong></td>
        <td class="font-monospace text-info">${uniqueId}</td>
        <td class="font-monospace text-warning">${port}</td>
        <td class="font-monospace">${psk}</td>
        <td>
            <a class="btn btn-sm btn-outline-info" href="/speaker/${uniqueId}/instructions" target="_blank">Instructions</a>
            <button class="btn btn-sm btn-outline-danger" onclick="deleteSpeaker('${uniqueId}', '${speakerName}')">Delete</button>
        </td>
    `;
    tableBody.appendChild(row);
    
    const sidebar = document.getElementById('preview-sidebar');
    const card = document.createElement('div');

    card.className = `card bg-dark border-secondary mb-3 preview-card position-relative`;
    card.id = `card-${uniqueId}`;
    card.setAttribute('onclick', `switchScene('${uniqueId}')`);
    card.innerHTML = `
        <img src="https://via.placeholder.com/640x360/1a1a1a/ffffff?text=${encodeURIComponent(speakerName)}" class="card-img-top" alt="${speakerName}">
        <div class="card-body p-2 text-center">
            <span class="small fw-bold">${speakerName}</span>
        </div>
    `;
    sidebar.appendChild(card);

}

function setCardLive(uniqueId, isSelected, isUp) {
    const card = document.getElementById(`card-${uniqueId}`);
    if (!card) return;
    card.classList.toggle('border-success', isSelected);
    card.classList.toggle('border-warning', !isUp);
    card.classList.toggle('border-danger', !isUp && isSelected);
    card.classList.toggle('shadow-lg', isSelected);
    card.classList.toggle('border-secondary', !isSelected);
    card.querySelector('.badge')?.remove();
    if (isSelected && isUp) {
        card.insertAdjacentHTML('afterbegin',
            '<span class="badge bg-success position-absolute top-0 end-0 m-2">Live</span>');
    } else if(isSelected && !isUp){
        card.insertAdjacentHTML('afterbegin',
            '<span class="badge bg-danger position-absolute top-0 end-0 m-2">Live and Down</span>');
    } else if(!isUp){
        card.insertAdjacentHTML('afterbegin',
            '<span class="badge bg-warning position-absolute top-0 end-0 m-2">Down</span>');
    }
}

// "ON AIR" badge in the navbar + signal-lost alert
function setOnAir(status) {
    const onAir = document.getElementById('on-air');
    const alertBox = document.getElementById('alert-box');
    onAir.textContent = `ON AIR: ${status.live_name}`;
    onAir.className = 'badge ' + (status.live_scene === 'Standby' ? 'bg-secondary' : status.is_up ? 'bg-success' : 'bg-danger');
    alertBox.textContent = status.is_up ? '' : `${status.live_name} has no signal!`;
    alertBox.classList.toggle('d-none', status.is_up);
}
