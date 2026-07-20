// ─── Panel Logic ─────────────────────────────────────────────
let ws;
let currentState = null;

// ─── DOM Refs ────────────────────────────────────────────────
const $ = (sel) => document.querySelector(sel);
const statusEl = $('#connection-status');
const statusText = statusEl.querySelector('.status-text');
const btnOverlay = $('#btn-toggle-overlay');
const btnReset = $('#btn-reset');
const inputTitle = $('#input-title');
const inputMap = $('#input-map');
const inputMatchNum = $('#input-match-num');
// Team count removed, replaced by slot range
const toggleSort = $('#toggle-sort');
const teamsGrid = $('#teams-grid');

const btnSaveNames = $('#btn-save-names');
const btnLoadNames = $('#btn-load-names');
const btnResetNames = $('#btn-reset-names');

// Stats
const statTeamsAlive = $('#stat-teams-alive');
const statPlayersAlive = $('#stat-players-alive');
const statEliminated = $('#stat-eliminated');
const statTotalFin = $('#stat-total-fin');

// ─── WebSocket ───────────────────────────────────────────────
function connect() {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  ws = new WebSocket(`${protocol}//${location.host}`);

  ws.onopen = () => {
    statusEl.className = 'status connected';
    statusText.textContent = 'Connected';
  };

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === 'state') {
      currentState = msg.data;
      syncUI();
    }
  };

  ws.onclose = () => {
    statusEl.className = 'status disconnected';
    statusText.textContent = 'Disconnected';
    setTimeout(connect, 2000);
  };

  ws.onerror = () => ws.close();
}

function send(data) {
  if (ws && ws.readyState === 1) {
    ws.send(JSON.stringify(data));
  }
}

// ─── Sync UI with State ──────────────────────────────────────
function syncUI() {
  if (!currentState) return;

  // Update match settings (only if not focused)
  if (document.activeElement !== inputTitle) {
    inputTitle.value = currentState.matchTitle;
  }
  inputMap.value = currentState.mapName;
  if (document.activeElement !== inputMatchNum) {
    inputMatchNum.value = currentState.matchNumber;
  }
  toggleSort.checked = currentState.sortByAlive;

  // Overlay toggle button
  if (currentState.showOverlay) {
    btnOverlay.textContent = '📺 Overlay ON';
    btnOverlay.classList.remove('off');
  } else {
    btnOverlay.textContent = '📺 Overlay OFF';
    btnOverlay.classList.add('off');
  }

  // Stats
  const teamsAlive = currentState.teams.filter(t => t.players.some(p => p)).length;
  const playersAlive = currentState.teams.reduce((s, t) => s + t.players.filter(p => p).length, 0);
  const totalPlayers = currentState.teams.length * 4;
  const totalFin = currentState.teams.reduce((s, t) => s + t.finishes, 0);

  statTeamsAlive.textContent = `${teamsAlive}/${currentState.teams.length}`;
  statPlayersAlive.textContent = `${playersAlive}/${totalPlayers}`;
  statEliminated.textContent = totalPlayers - playersAlive;
  statTotalFin.textContent = totalFin;

  // Render team cards
  renderTeamCards();
}

// ─── Render Team Cards ───────────────────────────────────────
function renderTeamCards() {
  const teams = currentState.teams;

  // Check if cards need full rebuild
  const existingCards = teamsGrid.querySelectorAll('.team-card');
  const needsRebuild = existingCards.length !== teams.length;

  if (needsRebuild) {
    teamsGrid.innerHTML = teams.map(team => buildTeamCardHTML(team)).join('');
    attachCardEvents();
  } else {
    // Update existing cards in place
    teams.forEach((team, idx) => {
      updateTeamCard(existingCards[idx], team);
    });
  }
}

function buildTeamCardHTML(team) {
  const aliveCount = team.players.filter(p => p).length;
  const isEliminated = aliveCount === 0;

  return `
    <div class="team-card ${isEliminated ? 'team-eliminated' : ''}" data-team-id="${team.id}">
      <div class="card-header">
        <span class="team-number">#${team.id}</span>
        <div class="card-actions">
          ${isEliminated
            ? `<button class="card-btn btn-revive" data-action="revive" data-id="${team.id}" title="Revive all players">REVIVE</button>`
            : `<button class="card-btn btn-elim" data-action="eliminate" data-id="${team.id}" title="Eliminate entire team">ELIM ALL</button>`
          }
        </div>
      </div>

      <input type="text" class="team-name-input" 
        data-id="${team.id}" 
        value="${escapeAttr(team.name)}" 
        placeholder="Team name"
        spellcheck="false">

      <div class="finishes-row">
        <span class="finishes-label">Finishes</span>
        <div class="finishes-controls">
          <button class="fin-btn" data-action="fin-dec" data-id="${team.id}">−</button>
          <span class="fin-value" data-fin-id="${team.id}">${team.finishes}</span>
          <button class="fin-btn" data-action="fin-inc" data-id="${team.id}">+</button>
        </div>
      </div>

      <div class="player-bars-row">
        ${team.players.map((alive, i) => `
          <div class="player-bar ${alive ? 'alive' : 'dead'}" 
               data-team-id="${team.id}" 
               data-player="${i}"
               title="Player ${i + 1}">
            P${i + 1}
          </div>
        `).join('')}
      </div>
    </div>
  `;
}

function updateTeamCard(cardEl, team) {
  const aliveCount = team.players.filter(p => p).length;
  const isEliminated = aliveCount === 0;

  // Update eliminated state
  if (isEliminated) {
    cardEl.classList.add('team-eliminated');
  } else {
    cardEl.classList.remove('team-eliminated');
  }

  // Update team number badge class
  const numEl = cardEl.querySelector('.team-number');
  if (numEl) numEl.textContent = `#${team.id}`;

  // Update action buttons
  const actionsEl = cardEl.querySelector('.card-actions');
  if (isEliminated) {
    actionsEl.innerHTML = `<button class="card-btn btn-revive" data-action="revive" data-id="${team.id}" title="Revive all players">REVIVE</button>`;
  } else {
    actionsEl.innerHTML = `<button class="card-btn btn-elim" data-action="eliminate" data-id="${team.id}" title="Eliminate entire team">ELIM ALL</button>`;
  }

  // Update name input (only if not focused)
  const nameInput = cardEl.querySelector('.team-name-input');
  if (nameInput && document.activeElement !== nameInput) {
    nameInput.value = team.name;
  }

  // Update finishes
  const finVal = cardEl.querySelector(`[data-fin-id="${team.id}"]`);
  if (finVal) finVal.textContent = team.finishes;

  // Update player bars
  const bars = cardEl.querySelectorAll('.player-bar');
  team.players.forEach((alive, i) => {
    if (bars[i]) {
      bars[i].className = `player-bar ${alive ? 'alive' : 'dead'}`;
    }
  });
}

// ─── Event Handlers ──────────────────────────────────────────
function attachCardEvents() {
  // Use event delegation on the grid
  // Already handled by the grid-level listener
}

// Grid-level event delegation
teamsGrid.addEventListener('click', (e) => {
  const target = e.target;

  // Player bar click
  if (target.classList.contains('player-bar')) {
    const teamId = parseInt(target.dataset.teamId);
    const playerIdx = parseInt(target.dataset.player);
    send({ type: 'togglePlayer', teamId, playerIndex: playerIdx });
    return;
  }

  // Action buttons
  const actionBtn = target.closest('[data-action]');
  if (actionBtn) {
    const action = actionBtn.dataset.action;
    const id = parseInt(actionBtn.dataset.id);

    switch (action) {
      case 'eliminate':
        send({ type: 'eliminateTeam', teamId: id });
        break;
      case 'revive':
        send({ type: 'reviveTeam', teamId: id });
        break;
      case 'fin-inc': {
        const team = currentState.teams.find(t => t.id === id);
        if (team) send({ type: 'updateFinishes', teamId: id, finishes: team.finishes + 1 });
        break;
      }
      case 'fin-dec': {
        const team = currentState.teams.find(t => t.id === id);
        if (team) send({ type: 'updateFinishes', teamId: id, finishes: Math.max(0, team.finishes - 1) });
        break;
      }
    }
  }
});

// Team name changes
teamsGrid.addEventListener('change', (e) => {
  if (e.target.classList.contains('team-name-input')) {
    const id = parseInt(e.target.dataset.id);
    send({ type: 'updateTeamName', teamId: id, name: e.target.value.toUpperCase() });
  }
});

// ─── Top Bar Controls ────────────────────────────────────────
btnOverlay.addEventListener('click', () => {
  send({ type: 'toggleOverlay', show: !currentState.showOverlay });
});

btnReset.addEventListener('click', () => {
  showConfirmDialog(
    'Reset Match?',
    'This will reset all kills and revive all players. Match number will increment by 1.',
    () => send({ type: 'resetMatch' })
  );
});

// Match settings
inputTitle.addEventListener('change', () => {
  send({ type: 'updateMatch', matchTitle: inputTitle.value });
});

inputMap.addEventListener('change', () => {
  send({ type: 'updateMatch', mapName: inputMap.value });
});

inputMatchNum.addEventListener('change', () => {
  send({ type: 'updateMatch', matchNumber: parseInt(inputMatchNum.value) || 1 });
});

const inputSlotStart = document.getElementById('input-slot-start');
const inputSlotEnd = document.getElementById('input-slot-end');
const btnApplySlots = document.getElementById('btn-apply-slots');
const btnKillNoshows = document.getElementById('btn-kill-noshows');

if (btnApplySlots) {
  btnApplySlots.addEventListener('click', () => {
    const startSlot = parseInt(inputSlotStart.value) || 1;
    const endSlot = parseInt(inputSlotEnd.value) || 20;
    
    showConfirmDialog(
      'Apply Slot Range?',
      `This will completely reset the lobby and create teams from Slot ${startSlot} to ${endSlot}. All points and names will be lost!`,
      () => send({ type: 'setSlotRange', startSlot, endSlot })
    );
  });
}

if (btnKillNoshows) {
  btnKillNoshows.addEventListener('click', () => {
    showConfirmDialog(
      'Kill No-Shows?',
      'This will eliminate any team that the Auto-Scanner has NOT seen in the last 15 seconds.',
      () => send({ type: 'eliminateNoShows' })
    );
  });
}

toggleSort.addEventListener('change', () => {
  send({ type: 'toggleSort', sortByAlive: toggleSort.checked });
});

// ─── Confirm Dialog ──────────────────────────────────────────
function showConfirmDialog(title, message, onConfirm) {
  const overlay = document.createElement('div');
  overlay.className = 'confirm-overlay';
  overlay.innerHTML = `
    <div class="confirm-dialog">
      <h3>${title}</h3>
      <p>${message}</p>
      <div class="confirm-buttons">
        <button class="btn btn-cancel" id="confirm-cancel">Cancel</button>
        <button class="btn btn-red" id="confirm-ok">Reset</button>
      </div>
    </div>
  `;
  document.body.appendChild(overlay);

  overlay.querySelector('#confirm-cancel').addEventListener('click', () => overlay.remove());
  overlay.querySelector('#confirm-ok').addEventListener('click', () => {
    onConfirm();
    overlay.remove();
  });
  overlay.addEventListener('click', (e) => {
    if (e.target === overlay) overlay.remove();
  });
}

// ─── Helpers ─────────────────────────────────────────────────
function escapeAttr(str) {
  return str.replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// ─── Team Roster Controls ────────────────────────────────────
if (btnSaveNames) {
  btnSaveNames.addEventListener('click', () => {
    if (!currentState) return;
    const names = currentState.teams.map(t => t.name);
    localStorage.setItem('bgmi_team_names', JSON.stringify(names));
    
    const originalText = btnSaveNames.textContent;
    btnSaveNames.textContent = 'Saved!';
    setTimeout(() => btnSaveNames.textContent = originalText, 2000);
  });
}

if (btnLoadNames) {
  btnLoadNames.addEventListener('click', () => {
    if (!currentState) return;
    const saved = localStorage.getItem('bgmi_team_names');
    if (saved) {
      try {
        const names = JSON.parse(saved);
        names.forEach((name, idx) => {
          if (idx < currentState.teams.length) {
            send({ type: 'updateTeamName', teamId: currentState.teams[idx].id, name: name });
          }
        });
        
        const originalText = btnLoadNames.textContent;
        btnLoadNames.textContent = 'Loaded!';
        setTimeout(() => btnLoadNames.textContent = originalText, 2000);
      } catch(e) {
        console.error('Failed to load team names', e);
      }
    } else {
      alert('No saved team names found. Click Save first!');
    }
  });
}

if (btnResetNames) {
  btnResetNames.addEventListener('click', () => {
    if (!currentState) return;
    showConfirmDialog(
      'Reset Team Names?',
      'This will reset all team names back to TEAM 1, TEAM 2, etc.',
      () => {
        currentState.teams.forEach((t, idx) => {
          send({ type: 'updateTeamName', teamId: t.id, name: `TEAM ${idx + 1}` });
        });
      }
    );
  });
}

const btnAutoRoster = $('#btn-auto-roster');
const inputRosterSS = $('#input-roster-ss');

if (btnAutoRoster && inputRosterSS) {
  btnAutoRoster.addEventListener('click', () => {
    inputRosterSS.click();
  });

  inputRosterSS.addEventListener('change', async (e) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;

    const originalText = btnAutoRoster.innerHTML;
    btnAutoRoster.innerHTML = '⏳ Uploading...';
    btnAutoRoster.disabled = true;

    const formData = new FormData();
    for (let i = 0; i < files.length; i++) {
      formData.append('screenshots', files[i]);
    }

    try {
      const response = await fetch('/upload-roster', {
        method: 'POST',
        body: formData
      });
      const result = await response.json();
      
      if (response.ok) {
        btnAutoRoster.innerHTML = '✅ Success!';
        console.log('OCR Results:', result.roster);
      } else {
        alert('OCR Failed: ' + (result.error || 'Unknown error'));
        btnAutoRoster.innerHTML = '❌ Failed';
      }
    } catch (err) {
      alert('Upload error: ' + err.message);
      btnAutoRoster.innerHTML = '❌ Error';
    }

    setTimeout(() => {
      btnAutoRoster.innerHTML = originalText;
      btnAutoRoster.disabled = false;
    }, 3000);
    
    // Clear input
    inputRosterSS.value = '';
  });
}
// ─── Start ───────────────────────────────────────────────────
connect();
