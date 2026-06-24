const express = require('express');
const { WebSocketServer } = require('ws');
const http = require('http');
const path = require('path');

const app = express();
const server = http.createServer(app);
const wss = new WebSocketServer({ server });

// Serve static files
app.use(express.static(path.join(__dirname, 'public')));

// ─── Game State ──────────────────────────────────────────────
let gameState = {
  teams: [],
  matchTitle: 'BGMI CUSTOM ROOM',
  mapName: 'ERANGEL',
  matchNumber: 1,
  showOverlay: true,
  sortByAlive: true
};

const defaultTeamNames = [
  "4 MAN DESTROYERS",
  "INIMICALS ESPORTS",
  "TEAM 4 MANTRA",
  "TEAM JRG",
  "ZENITH UNITED",
  "ANGRY OFFICIALS",
  "7 SKY ESPORTS",
  "TEAM NINJA",
  "TEAM YODDHA",
  "ZONEOUT ESPORTS",
  "ANGRY ESPORTS",
  "BLAZE ACADEMY",
  "SHADOW REAPERS ESPORTS",
  "TEAM XUVON",
  "ENVY YOUTH",
  "TEAM REQUIEM",
  "HAGEMARU ESPORTS",
  "TEAM AGNI",
  "SENTINELS ESPORTS",
  "TEAM 295 ESPORTS"
];

function initDefaultTeams(count = 20) {
  gameState.teams = [];
  for (let i = 0; i < count; i++) {
    gameState.teams.push({
      id: i + 1,
      name: defaultTeamNames[i] || `TEAM ${i + 1}`,
      finishes: 0,
      players: [true, true, true, true],
      eliminated: false
    });
  }
}

initDefaultTeams(20);

// ─── WebSocket Handling ──────────────────────────────────────
function broadcast(data) {
  const message = JSON.stringify(data);
  wss.clients.forEach(client => {
    if (client.readyState === 1) {
      client.send(message);
    }
  });
}

wss.on('connection', (ws) => {
  console.log('Client connected');
  ws.send(JSON.stringify({ type: 'state', data: gameState }));

  ws.on('message', (raw) => {
    try {
      const msg = JSON.parse(raw);

      switch (msg.type) {
        case 'togglePlayer': {
          const team = gameState.teams.find(t => t.id === msg.teamId);
          if (team) {
            const wasEliminated = team.eliminated;
            team.players[msg.playerIndex] = !team.players[msg.playerIndex];
            team.eliminated = team.players.every(p => !p);
            
            if (!wasEliminated && team.eliminated) {
               broadcast({ type: 'teamEliminated', data: { name: team.name, finishes: team.finishes, id: team.id } });
            }
          }
          break;
        }

        case 'updateFinishes': {
          const team = gameState.teams.find(t => t.id === msg.teamId);
          if (team) team.finishes = Math.max(0, msg.finishes);
          break;
        }

        case 'updateTeamName': {
          const team = gameState.teams.find(t => t.id === msg.teamId);
          if (team) team.name = msg.name;
          break;
        }

        case 'updateMatch': {
          if (msg.matchTitle !== undefined) gameState.matchTitle = msg.matchTitle;
          if (msg.mapName !== undefined) gameState.mapName = msg.mapName;
          if (msg.matchNumber !== undefined) gameState.matchNumber = msg.matchNumber;
          break;
        }

        case 'toggleOverlay': {
          gameState.showOverlay = msg.show;
          break;
        }

        case 'toggleSort': {
          gameState.sortByAlive = msg.sortByAlive;
          break;
        }

        case 'resetMatch': {
          gameState.teams.forEach(team => {
            team.finishes = 0;
            team.players = [true, true, true, true];
            team.eliminated = false;
          });
          gameState.matchNumber = (gameState.matchNumber || 0) + 1;
          break;
        }

        case 'eliminateTeam': {
          const team = gameState.teams.find(t => t.id === msg.teamId);
          if (team && !team.eliminated) {
            team.players = [false, false, false, false];
            team.eliminated = true;
            broadcast({ type: 'teamEliminated', data: { name: team.name, finishes: team.finishes, id: team.id } });
          }
          break;
        }

        case 'reviveTeam': {
          const team = gameState.teams.find(t => t.id === msg.teamId);
          if (team) {
            team.players = [true, true, true, true];
            team.eliminated = false;
          }
          break;
        }

        case 'setTeamCount': {
          const count = Math.min(Math.max(msg.count, 1), 25);
          if (count > gameState.teams.length) {
            for (let i = gameState.teams.length; i < count; i++) {
              gameState.teams.push({
                id: i + 1,
                name: `TEAM ${i + 1}`,
                finishes: 0,
                players: [true, true, true, true],
                eliminated: false
              });
            }
          } else {
            gameState.teams = gameState.teams.slice(0, count);
          }
          break;
        }

        case 'getState': {
          ws.send(JSON.stringify({ type: 'state', data: gameState }));
          return; // Don't broadcast for getState
        }

        default:
          console.log('Unknown message type:', msg.type);
          return;
      }

      // Broadcast updated state to all clients
      broadcast({ type: 'state', data: gameState });

    } catch (e) {
      console.error('Error processing message:', e);
    }
  });

  ws.on('close', () => console.log('Client disconnected'));
});

// ─── Start Server ────────────────────────────────────────────
const PORT = process.env.PORT || 3000;
server.listen(PORT, () => {
  console.log('');
  console.log('  ╔══════════════════════════════════════════════════╗');
  console.log('  ║        🎮 BGMI PRODUCTION OVERLAY SERVER        ║');
  console.log('  ╠══════════════════════════════════════════════════╣');
  console.log(`  ║  📺 Overlay:  http://localhost:${PORT}/overlay.html   ║`);
  console.log(`  ║  🎛️  Panel:    http://localhost:${PORT}/panel.html     ║`);
  console.log('  ╠══════════════════════════════════════════════════╣');
  console.log('  ║  Add overlay URL as Browser Source in OBS       ║');
  console.log('  ║  Resolution: 1920 x 1080                       ║');
  console.log('  ╚══════════════════════════════════════════════════╝');
  console.log('');
});
