"""
BGMI Auto-Detection — Kill Feed Watcher
=========================================
Continuously monitors the BGMI kill feed in BlueStacks,
reads kills/knocks via OCR, matches player names to the roster,
and auto-updates the alive status panel via WebSocket.

Usage:
    python killfeed.py

Prerequisites:
    1. Run roster_ocr.py first to create roster.json
    2. Run calibrate.py first to set kill feed region
    3. Start the Node.js server (node server.js)
    4. Open BGMI in BlueStacks in spectator mode
"""

import sys
import os
import time
import json
import threading
import cv2
import numpy as np
import mss

sys.path.insert(0, os.path.dirname(__file__))
from utils import (
    load_config, load_roster, build_lookup_table, fast_lookup,
    strip_special_chars, preprocess_for_ocr,
    log_kill, log_info, log_warn, log_error, log_success, Colors
)

# ─── OCR Engine ───────────────────────────────────────────────────
_reader = None

def get_ocr_reader():
    """Initialize EasyOCR reader (lazy loading)"""
    global _reader
    if _reader is None:
        log_info("Loading OCR engine (first time takes ~30 seconds)...")
        import easyocr
        _reader = easyocr.Reader(['en'], gpu=False)
        log_success("OCR engine loaded!")
    return _reader

# ─── WebSocket Client ────────────────────────────────────────────
class WebSocketClient:
    """WebSocket client that connects to the overlay server"""
    
    def __init__(self, url):
        self.url = url
        self.ws = None
        self.connected = False
        self.current_state = None
    
    def connect(self):
        """Connect to the WebSocket server"""
        import websocket
        
        try:
            self.ws = websocket.WebSocket()
            self.ws.connect(self.url)
            self.connected = True
            
            # Receive initial state
            raw = self.ws.recv()
            msg = json.loads(raw)
            if msg['type'] == 'state':
                self.current_state = msg['data']
            
            log_success(f"Connected to server: {self.url}")
            return True
        except Exception as e:
            log_error(f"Could not connect to server: {e}")
            self.connected = False
            return False
    
    def send(self, message):
        """Send a message to the server"""
        if not self.connected:
            log_warn("Not connected to server. Trying to reconnect...")
            if not self.connect():
                return False
        
        try:
            self.ws.send(json.dumps(message))
            # Receive updated state
            raw = self.ws.recv()
            msg = json.loads(raw)
            if msg['type'] == 'state':
                self.current_state = msg['data']
            return True
        except Exception as e:
            log_error(f"Send failed: {e}")
            self.connected = False
            return False
    
    def kill_player(self, team_id, player_index):
        """Mark a player as dead"""
        return self.send({
            'type': 'togglePlayer',
            'teamId': team_id,
            'playerIndex': player_index
        })
    
    def add_finish(self, team_id):
        """Add +1 finish to a team"""
        if self.current_state:
            team = next((t for t in self.current_state['teams'] if t['id'] == team_id), None)
            if team:
                return self.send({
                    'type': 'updateFinishes',
                    'teamId': team_id,
                    'finishes': team['finishes'] + 1
                })
        return False
    
    def is_player_alive(self, team_id, player_index):
        """Check if a player is still alive"""
        if self.current_state:
            team = next((t for t in self.current_state['teams'] if t['id'] == team_id), None)
            if team and player_index < len(team['players']):
                return team['players'][player_index]
        return True  # Assume alive if we don't know
    
    def close(self):
        if self.ws:
            self.ws.close()

# ─── Kill Feed Parser ────────────────────────────────────────────
class KillFeedParser:
    """Parses the kill feed region to extract kill/knock events"""
    
    def __init__(self, config, roster, ws_client):
        self.config = config
        self.roster = roster
        self.lookup = build_lookup_table(roster)
        self.ws = ws_client
        self.processed_lines = set()  # Track already-processed feed entries
        self.last_feed_hash = None
        self.debug_dir = os.path.join(os.path.dirname(__file__), 'debug')
        self.frame_count = 0
        
        # Kill feed region
        region = config['killfeed_region']
        self.region = {
            'left': region['x'],
            'top': region['y'],
            'width': region['width'],
            'height': region['height']
        }
    
    def capture_killfeed(self):
        """Capture the kill feed region of the screen"""
        with mss.mss() as sct:
            screenshot = sct.grab(self.region)
            return np.array(screenshot)
    
    def has_feed_changed(self, frame):
        """Quick check if the kill feed has changed (avoid redundant OCR)"""
        # Compute a simple hash of the frame
        small = cv2.resize(frame, (100, 50))
        gray = cv2.cvtColor(small, cv2.COLOR_BGRA2GRAY) if small.shape[2] == 4 else cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        current_hash = hash(gray.tobytes())
        
        if current_hash == self.last_feed_hash:
            return False
        
        self.last_feed_hash = current_hash
        return True
    
    def parse_feed_line(self, text):
        """
        Parse a single kill feed line to extract attacker and victim names.
        """
        text = text.strip()
        if len(text) < 3:
            return None
        return text

    def detect_action(self, icon_crop, line_key):
        """
        Determine if the action is a KILL or KNOCK by analyzing the icon crop.
        For now, this saves the icons to the debug folder so the user can verify them,
        and defaults to KILLED.
        """
        # Save the icon for analysis
        if self.config.get('debug_mode'):
            icon_dir = os.path.join(self.debug_dir, 'icons')
            os.makedirs(icon_dir, exist_ok=True)
            cv2.imwrite(os.path.join(icon_dir, f"{line_key}.png"), icon_crop)
            
        # TODO: Implement template matching for knock/kill icons.
        # Returning KILLED as default until we have templates.
        return 'KILLED'
        
    def process_frame(self):
        """Capture and process one frame of the kill feed"""
        # Capture
        frame = self.capture_killfeed()
        
        # Check if feed changed
        if not self.has_feed_changed(frame):
            return []
        
        self.frame_count += 1
        
        # Convert BGRA to BGR
        if frame.shape[2] == 4:
            frame_bgr = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        else:
            frame_bgr = frame
        
        # Save debug screenshot periodically
        if self.config.get('save_debug_screenshots') and self.frame_count % 20 == 0:
            os.makedirs(self.debug_dir, exist_ok=True)
            cv2.imwrite(
                os.path.join(self.debug_dir, f'killfeed_frame_{self.frame_count}.png'),
                frame_bgr
            )
        
        # Preprocess for OCR
        processed = preprocess_for_ocr(frame_bgr)
        
        # Run OCR — get individual text blocks with their positions
        reader = get_ocr_reader()
        results = reader.readtext(frame_bgr, detail=1, paragraph=False)
        
        if not results:
            return []
        
        # Group text blocks into lines based on Y position
        # Each kill feed line has text blocks at roughly the same Y coordinate
        lines = self._group_into_lines(results)
        
        events = []
        
        for line_texts in lines:
            # Each line should have at least 2 text blocks (attacker name, victim name)
            # The weapon icon in the middle won't be read as text
            if len(line_texts) < 2:
                continue
            
            # The leftmost text is the attacker, rightmost is the victim
            # Sort by x position
            line_texts.sort(key=lambda t: t[0][0][0])  # Sort by left x of bounding box
            
            attacker_text = line_texts[0][1].strip()
            victim_text = line_texts[-1][1].strip()
            
            # Create a unique key for this feed line to avoid duplicates
            line_key = f"{strip_special_chars(attacker_text)}_{strip_special_chars(victim_text)}"
            
            attacker_bbox = line_texts[0][0]
            victim_bbox = line_texts[-1][0]
            
            # Estimate the icon bounding box between the two texts
            icon_left = int(attacker_bbox[1][0])  # Top-right X of attacker
            icon_right = int(victim_bbox[0][0])   # Top-left X of victim
            icon_top = int(min(attacker_bbox[0][1], victim_bbox[0][1]))
            icon_bottom = int(max(attacker_bbox[2][1], victim_bbox[2][1]))
            
            # Make sure coordinates are valid
            if 0 <= icon_top < icon_bottom <= frame_bgr.shape[0] and 0 <= icon_left < icon_right <= frame_bgr.shape[1]:
                icon_crop = frame_bgr[icon_top:icon_bottom, icon_left:icon_right]
                action = self.detect_action(icon_crop, line_key)
            else:
                action = 'KILLED'
            
            # Create a unique key for this feed line to avoid duplicates
            if line_key in self.processed_lines:
                continue
            
            # Try to match both names to the roster
            attacker_match = fast_lookup(
                attacker_text, self.lookup, self.roster,
                threshold=self.config.get('fuzzy_match_threshold', 65)
            )
            
            victim_match = fast_lookup(
                victim_text, self.lookup, self.roster,
                threshold=self.config.get('fuzzy_match_threshold', 65)
            )
            
            if attacker_match and victim_match:
                # We found both players!
                event = {
                    'attacker': attacker_text,
                    'attacker_team': attacker_match['team_id'],
                    'attacker_confidence': attacker_match['confidence'],
                    'victim': victim_text,
                    'victim_team': victim_match['team_id'],
                    'victim_player_index': victim_match['player_index'],
                    'victim_confidence': victim_match['confidence'],
                    'action': action
                }
                
                events.append(event)
                self.processed_lines.add(line_key)
                
            elif attacker_match and not victim_match:
                log_warn(f"Found attacker '{attacker_text}' (Team {attacker_match['team_id']}) but could not match victim '{victim_text}'")
            elif victim_match and not attacker_match:
                log_warn(f"Could not match attacker '{attacker_text}' but found victim '{victim_text}' (Team {victim_match['team_id']})")
        
        return events
    
    def _group_into_lines(self, results):
        """
        Group OCR text blocks into lines based on their Y coordinate.
        Text blocks on the same line will have similar Y values.
        """
        if not results:
            return []
        
        # Sort by Y position (top of bounding box)
        sorted_results = sorted(results, key=lambda r: r[0][0][1])
        
        lines = []
        current_line = [sorted_results[0]]
        current_y = sorted_results[0][0][0][1]
        
        for result in sorted_results[1:]:
            y = result[0][0][1]
            # If Y difference is small (< 20 pixels), same line
            if abs(y - current_y) < 20:
                current_line.append(result)
            else:
                lines.append(current_line)
                current_line = [result]
                current_y = y
        
        if current_line:
            lines.append(current_line)
        
        return lines

# ─── Main Loop ────────────────────────────────────────────────────
def main():
    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"  {Colors.CYAN}BGMI Kill Feed Auto-Watcher{Colors.RESET}")
    print(f"  Monitoring kill feed & updating overlay in real-time")
    print(f"{Colors.BOLD}{'='*60}{Colors.RESET}\n")
    
    # Load config
    config = load_config()
    log_info("Config loaded")
    
    # Load roster
    roster = load_roster()
    if roster is None:
        log_error("No roster found! Run roster_ocr.py first.")
        sys.exit(1)
    
    total_players = sum(len(t['players']) for t in roster['teams'])
    log_success(f"Roster loaded: {len(roster['teams'])} teams, {total_players} players")
    
    # Connect to server
    ws = WebSocketClient(config['server_url'])
    if not ws.connect():
        log_error("Could not connect to server. Is `node server.js` running?")
        sys.exit(1)
    
    # Initialize parser
    parser = KillFeedParser(config, roster, ws)
    
    # Pre-load OCR engine
    get_ocr_reader()
    
    interval = config.get('ocr_interval_ms', 500) / 1000.0
    
    print(f"\n{Colors.BOLD}{'─'*60}{Colors.RESET}")
    log_info(f"Watching kill feed every {int(interval * 1000)}ms")
    log_info(f"Region: x={config['killfeed_region']['x']}, y={config['killfeed_region']['y']}, "
             f"w={config['killfeed_region']['width']}, h={config['killfeed_region']['height']}")
    log_info("Press Ctrl+C to stop")
    print(f"{Colors.BOLD}{'─'*60}{Colors.RESET}\n")
    
    kill_count = 0
    
    try:
        while True:
            events = parser.process_frame()
            
            for event in events:
                # Log the event
                log_kill(
                    event['attacker'], event['attacker_team'],
                    event['victim'], event['victim_team'],
                    event['action'],
                    event['attacker_confidence'],
                    event['victim_confidence']
                )
                
                # Update the server
                # 1. Mark victim as dead
                if ws.is_player_alive(event['victim_team'], event['victim_player_index']):
                    ws.kill_player(event['victim_team'], event['victim_player_index'])
                    log_info(f"  → Marked {event['victim']} (Team {event['victim_team']}, P{event['victim_player_index']+1}) as DEAD")
                
                # 2. Add finish to attacker's team
                ws.add_finish(event['attacker_team'])
                log_info(f"  → Added +1 finish to Team {event['attacker_team']}")
                
                kill_count += 1
            
            time.sleep(interval)
    
    except KeyboardInterrupt:
        print(f"\n\n{Colors.BOLD}{'='*60}{Colors.RESET}")
        log_info(f"Stopped. Total kills detected: {kill_count}")
        print(f"{Colors.BOLD}{'='*60}{Colors.RESET}\n")
    finally:
        ws.close()

if __name__ == '__main__':
    main()
