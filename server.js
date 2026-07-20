const express = require('express');
const { WebSocketServer } = require('ws');
const http = require('http');
const path = require('path');
const multer = require('multer');
const { exec } = require('child_process');
const fs = require('fs');

const app = express();
const server = http.createServer(app);
const wss = new WebSocketServer({ server });

// Serve static files
app.use(express.static(path.join(__dirname, 'public')));

// ─── File Upload & OCR ─────────────────────────────────────────
const uploadDir = path.join(__dirname, 'auto', 'debug');
if (!fs.existsSync(uploadDir)) {
  fs.mkdirSync(uploadDir, { recursive: true });
}

const storage = multer.diskStorage({
  destination: function (req, file, cb) {
    cb(null, uploadDir);
  },
  filename: function (req, file, cb) {
    cb(null, 'slot_screenshot_latest.png');
  }
});
const upload = multer({ storage: storage });

app.post('/upload-roster', upload.array('screenshots', 10), (req, res) => {
  if (!req.files || req.files.length === 0) {
    return res.status(400).json({ error: 'No files uploaded' });
  }

  const scriptPath = path.join(__dirname, 'auto', 'roster_ocr.py');
  
  // Create a space-separated list of quoted paths
  const imagePaths = req.files.map(f => `"${f.path}"`).join(' ');
  
  console.log(`Running OCR script on multiple images...`);
  // Note: we might need to use 'python' or 'python3' depending on the environment
  exec(`python "${scriptPath}" ${imagePaths}`, (error, stdout, stderr) => {
    if (error) {
      console.error(`OCR Error: ${error.message}`);
      return res.status(500).json({ error: 'OCR processing failed', details: error.message });
    }
    
    // Read the newly generated roster.json
    const rosterPath = path.join(__dirname, 'auto', 'roster.json');
    if (fs.existsSync(rosterPath)) {
      try {
        const rosterData = JSON.parse(fs.readFileSync(rosterPath, 'utf8'));
        
        // Broadcast the loadRoster message so the server processes it correctly
        // Instead of having the client send loadRoster, the server can just do what loadRoster does.
        if (rosterData.teams && Array.isArray(rosterData.teams)) {
          rosterData.teams.forEach((rosterTeam, idx) => {
            // rosterTeam contains { slot, teamId, players: [{ original, stripped }] }
            // we will format the team name based on players, or we can just update the team name to something
            // Usually the roster returns just the players. The previous script didn't extract team name, 
            // but the users want player names in the team name field, or a custom formatted string.
            // Let's create a combined string of player names to show in the panel.
            if (idx < gameState.teams.length) {
              const playerNames = rosterTeam.players.filter(p => !p.original.startsWith('PLAYER_')).map(p => p.original).join(', ');
              if (playerNames) {
                 gameState.teams[idx].name = playerNames;
              }
            }
          });
          console.log(`Roster loaded from uploaded image: ${rosterData.teams.length} teams updated`);
          broadcast({ type: 'state', data: gameState });
        }

        res.json({ success: true, message: 'OCR completed successfully', roster: rosterData });
      } catch (parseError) {
         console.error('Error parsing roster.json:', parseError);
         res.status(500).json({ error: 'Failed to read OCR results' });
      }
    } else {
      res.status(500).json({ error: 'OCR did not generate roster.json' });
    }
  });
});

// ─── Game State ──────────────────────────────────────────────
let gameState = {
  teams: [],
  matchTitle: 'BGMI CUSTOM ROOM',
  mapName: 'ERANGEL',
  matchNumber: 1,
  showOverlay: true,
  sortByAlive: true
};

// Slot-to-team-name mapping (from Weekly War slot list)
const slotTeamNames = {
  5: "ELEMENTRIX ESPORTS",
  6: "ELITE UNDERGODS",
  7: "NOVA FORCE",
  8: "BLOODLUST ESPORTS",
  9: "HAGEMARU",
  10: "SHADOW FORCE ESPORTS",
  11: "VALOR ESPORTS",
  12: "4 MAVERICKS",
  13: "WINTER ESPORT",
  14: "SIGNED TO GOD (STG)",
  15: "TOXIC WORLD",
  16: "ZENEX ESPORTS",
  17: "KYRO ESPORTS",
  18: "DOWN ZERO ESPORTS",
  19: "TITAN BLAST",
  20: "BLOOD HUNTERS ESPORTS",
  21: "ARCANE ENFORCERS",
  22: "TEAM NINJA"
};

function initDefaultTeams() {
  gameState.teams = [];
  for (let slot = 5; slot <= 22; slot++) {
    gameState.teams.push({
      id: slot,
      name: slotTeamNames[slot] || `TEAM ${slot}`,
      finishes: 0,
      players: [true, true, true, true],
      eliminated: false
    });
  }
}

initDefaultTeams();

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

        case 'bulkStatsUpdate': {
          if (Array.isArray(msg.teams)) {
            let stateChanged = false;
            msg.teams.forEach(update => {
              const team = gameState.teams.find(t => t.id === update.teamId);
              if (team) {
                // Update lastSeen timestamp when we receive stats for this team
                team.lastSeen = Date.now();
                
                if (update.finishes !== undefined && update.finishes > team.finishes) {
                   team.finishes = update.finishes;
                   stateChanged = true;
                }
                if (Array.isArray(update.players_alive)) {
                   const wasEliminated = team.eliminated;
                   // Only allow Alive -> Dead transitions. Once dead, stay dead.
                   team.players = team.players.map((currentAlive, i) => {
                       const newAlive = update.players_alive[i];
                       return currentAlive && newAlive; // If currently dead, stay dead.
                   });
                   team.eliminated = team.players.every(p => !p);
                   
                   if (!wasEliminated && team.eliminated) {
                     broadcast({ type: 'teamEliminated', data: { name: team.name, finishes: team.finishes, id: team.id } });
                   }
                   stateChanged = true;
                }
              }
            });
            // If we only broadcast when things change, it saves bandwidth
            if (!stateChanged) return;
          }
          break;
        }

        case 'setSlotRange': {
          const start = Math.max(1, msg.startSlot);
          const end = Math.max(start, msg.endSlot);
          
          gameState.teams = [];
          for (let i = start; i <= end; i++) {
            gameState.teams.push({
              id: i,
              name: slotTeamNames[i] || `TEAM ${i}`,
              finishes: 0,
              players: [true, true, true, true],
              eliminated: false,
              lastSeen: null
            });
          }
          break;
        }

        case 'eliminateNoShows': {
          const cutoff = Date.now() - 15000; // 15 seconds
          let stateChanged = false;
          
          gameState.teams.forEach(team => {
            // If team was never seen, or hasn't been seen in 15 seconds
            if (!team.eliminated && (!team.lastSeen || team.lastSeen < cutoff)) {
              team.players = [false, false, false, false];
              team.eliminated = true;
              broadcast({ type: 'teamEliminated', data: { name: team.name, finishes: team.finishes, id: team.id } });
              stateChanged = true;
            }
          });
          
          if (!stateChanged) return;
          break;
        }

        case 'loadRoster': {
          // Bulk update team names from the Python OCR roster
          if (msg.teams && Array.isArray(msg.teams)) {
            msg.teams.forEach((rosterTeam, idx) => {
              if (idx < gameState.teams.length) {
                gameState.teams[idx].name = rosterTeam.name;
              }
            });
            console.log(`Roster loaded: ${msg.teams.length} teams updated`);
          }
          break;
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
