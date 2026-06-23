# BGMI Production Casting Overlay

Real-time alive player stats overlay for BGMI (Battlegrounds Mobile India) tournament casting via OBS.

## Features
- 🎮 Live player alive/eliminated status with animated bars
- 📊 Team finishes (kills) counter
- 📺 OBS Browser Source overlay (1920x1080, transparent background)
- 🎛️ Web-based control panel for operators
- ⚡ Real-time sync via WebSocket
- 📱 Mobile-friendly control panel

## Setup

### Deploy to Render (Recommended)
1. Push this repo to GitHub
2. Go to [render.com](https://render.com) → New → Web Service
3. Connect your GitHub repo
4. Render auto-detects settings from `render.yaml`
5. Click Deploy

### Run Locally
```bash
npm install
node server.js
```

## Usage
- **Control Panel**: `https://your-app.onrender.com/panel.html`
- **OBS Overlay**: Add `https://your-app.onrender.com/overlay.html` as Browser Source (1920x1080)
