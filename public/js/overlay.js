// ─── Overlay Logic ───────────────────────────────────────────
let ws;
let currentState = null;
let previousPlayers = {}; // Track previous alive state for animations

function connect() {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  ws = new WebSocket(`${protocol}//${location.host}`);

  ws.onopen = () => {
    console.log('[Overlay] Connected');
  };

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === 'state') {
      const oldState = currentState;
      currentState = msg.data;
      renderOverlay(oldState);
    } else if (msg.type === 'teamEliminated') {
      showEliminationBanner(msg.data);
    }
  };

  ws.onclose = () => {
    console.log('[Overlay] Disconnected, reconnecting in 2s...');
    setTimeout(connect, 2000);
  };

  ws.onerror = () => ws.close();
}

function renderOverlay(oldState) {
  if (!currentState) return;

  const container = document.getElementById('overlay-container');
  const teamList = document.getElementById('team-list');
  const matchTitle = document.getElementById('match-title');
  const matchMap = document.getElementById('match-map');
  const matchNumber = document.getElementById('match-number');

  // Update match info
  matchTitle.textContent = currentState.matchTitle || 'BGMI CUSTOM ROOM';
  matchMap.textContent = currentState.mapName || 'ERANGEL';
  matchNumber.textContent = currentState.matchNumber || 1;

  // Show/hide overlay
  if (!currentState.showOverlay) {
    container.classList.add('hidden');
    container.classList.remove('visible');
    return;
  }
  container.classList.remove('hidden');
  container.classList.add('visible');

  // Build old player map for animation detection
  const oldPlayerMap = {};
  if (oldState && oldState.teams) {
    oldState.teams.forEach(t => {
      oldPlayerMap[t.id] = [...t.players];
    });
  }

  // Sort teams: alive first, then eliminated (if sort enabled)
  let displayTeams = [...currentState.teams];
  if (currentState.sortByAlive) {
    displayTeams.sort((a, b) => {
      const aAlive = a.players.filter(p => p).length;
      const bAlive = b.players.filter(p => p).length;
      if (aAlive === 0 && bAlive > 0) return 1;
      if (aAlive > 0 && bAlive === 0) return -1;
      return 0;
    });
  }

  // Count alive teams & players
  const aliveTeams = currentState.teams.filter(t => t.players.some(p => p)).length;
  const alivePlayers = currentState.teams.reduce((sum, t) => sum + t.players.filter(p => p).length, 0);

  // Render team rows
  teamList.innerHTML = displayTeams.map(team => {
    const aliveCount = team.players.filter(p => p).length;
    const isEliminated = aliveCount === 0;
    const oldPlayers = oldPlayerMap[team.id];

    const barsHtml = team.players.map((alive, i) => {
      let extraClass = alive ? 'alive' : 'dead';
      // Detect if player just died (was alive before, now dead)
      if (!alive && oldPlayers && oldPlayers[i] === true) {
        extraClass = 'just-died';
      }
      return `<div class="alive-bar ${extraClass}"></div>`;
    }).join('');

    return `
      <div class="team-row ${isEliminated ? 'eliminated' : ''}">
        <span class="team-name">${escapeHtml(team.name)}</span>
        <span class="team-finishes">${team.finishes}</span>
        <div class="alive-indicators">${barsHtml}</div>
      </div>
    `;
  }).join('');

  // Add alive summary after team list
  const existingBadge = document.querySelector('.teams-alive-badge');
  if (existingBadge) existingBadge.remove();

  const badge = document.createElement('div');
  badge.className = 'teams-alive-badge';
  badge.innerHTML = `
    TEAMS ALIVE: <span class="count">${aliveTeams}/${currentState.teams.length}</span>
    &nbsp;&nbsp;|&nbsp;&nbsp;
    PLAYERS: <span class="count">${alivePlayers}/${currentState.teams.length * 4}</span>
  `;
  teamList.after(badge);
}

function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

// Start connection
connect();

let eliminationTimeout;
function showEliminationBanner(teamData) {
  const banner = document.getElementById('elimination-banner');
  const nameEl = document.getElementById('elim-team-name');
  const finishesEl = document.getElementById('elim-finishes');

  nameEl.textContent = teamData.name;
  finishesEl.textContent = `${teamData.finishes} FINISH${teamData.finishes === 1 ? '' : 'ES'}`;

  // Clear any existing timeout to reset animation if it happens quickly
  clearTimeout(eliminationTimeout);

  banner.classList.remove('show');
  
  // Small delay to allow DOM to process class removal before adding it back
  setTimeout(() => {
    banner.classList.add('show');
    
    // Hide after 5 seconds
    eliminationTimeout = setTimeout(() => {
      banner.classList.remove('show');
    }, 5000);
  }, 50);
}
