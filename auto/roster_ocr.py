"""
BGMI Auto-Detection — Roster Extractor
=======================================
Extracts team rosters from BGMI spectator slot screenshots.

Usage:
    python roster_ocr.py "C:\\path\\to\\slot_screenshot.png"

The script will:
1. Load the slot screenshot
2. Detect individual team slot boxes
3. Crop each slot and run OCR
4. Extract team numbers and player names
5. Save the roster to roster.json
"""

import sys
import os
import json
import cv2
import numpy as np

# Add parent dir to path
sys.path.insert(0, os.path.dirname(__file__))
from utils import (
    strip_special_chars, save_roster, load_config,
    preprocess_slot_for_ocr, log_info, log_warn, log_error, log_success, Colors
)

# ─── OCR Engine ───────────────────────────────────────────────────
_reader = None

def get_ocr_reader():
    """Initialize EasyOCR reader (lazy loading — only loads once)"""
    global _reader
    if _reader is None:
        log_info("Loading OCR engine (first time takes ~30 seconds)...")
        import easyocr
        _reader = easyocr.Reader(['en'], gpu=False)
        log_success("OCR engine loaded!")
    return _reader

def ocr_read(image):
    """
    Read text from an image using EasyOCR.
    
    Args:
        image: numpy array (grayscale or BGR)
    
    Returns:
        List of detected text strings
    """
    reader = get_ocr_reader()
    results = reader.readtext(image, detail=1, paragraph=False)
    return results

# ─── Slot Detection ──────────────────────────────────────────────
def detect_slot_grid(image):
    """
    Detect individual team slot boxes in the spectator screenshot.
    """
    # Load custom crop params if available
    config = load_config()
    fixed_slots = config.get('fixed_slots')
    
    if fixed_slots and len(fixed_slots) > 0:
        log_info("Using exact fixed coordinates from config.json")
        # Convert {"x1", "y1", "x2", "y2"} to (x, y, w, h)
        slots = []
        for s in fixed_slots:
            w = s['x2'] - s['x1']
            h = s['y2'] - s['y1']
            slots.append((s['x1'], s['y1'], w, h))
        return slots
        
    crop_params = config.get('slot_crop_params', {})
    
    h, w = image.shape[:2]
    
    # Convert to grayscale
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    
    # Edge detection to find slot boundaries
    edges = cv2.Canny(gray, 50, 150)
    
    # Dilate edges to connect nearby lines
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    dilated = cv2.dilate(edges, kernel, iterations=2)
    
    # Find contours
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    
    # Filter contours by size (slots are rectangular and have a minimum size)
    min_width_pct = crop_params.get('min_width_pct', 0.12)
    min_height_pct = crop_params.get('min_height_pct', 0.08)
    max_width_pct = crop_params.get('max_width_pct', 0.45)
    max_height_pct = crop_params.get('max_height_pct', 0.35)
    pad = crop_params.get('padding', 5)
    
    min_slot_width = w * min_width_pct
    min_slot_height = h * min_height_pct
    max_slot_width = w * max_width_pct
    max_slot_height = h * max_height_pct
    
    slots = []
    for contour in contours:
        x, y, cw, ch = cv2.boundingRect(contour)
        if (min_slot_width < cw < max_slot_width and 
            min_slot_height < ch < max_slot_height):
            # Add some padding
            x = max(0, x - pad)
            y = max(0, y - pad)
            cw = min(w - x, cw + 2 * pad)
            ch = min(h - y, ch + 2 * pad)
            slots.append((x, y, cw, ch))
    
    # Sort by position: top-to-bottom, then left-to-right
    slots.sort(key=lambda s: (s[1] // 50, s[0]))
    
    # Remove overlapping slots (keep larger ones)
    filtered = []
    for slot in slots:
        is_overlap = False
        for existing in filtered:
            # Check if centers are too close
            cx1 = slot[0] + slot[2] // 2
            cy1 = slot[1] + slot[3] // 2
            cx2 = existing[0] + existing[2] // 2
            cy2 = existing[1] + existing[3] // 2
            if abs(cx1 - cx2) < min_slot_width * 0.5 and abs(cy1 - cy2) < min_slot_height * 0.5:
                is_overlap = True
                break
        if not is_overlap:
            filtered.append(slot)
    
    return filtered

def fallback_grid_split(image, rows=3, cols=3):
    """
    If automatic slot detection fails, fall back to splitting the image
    into a fixed grid. The user's slot screenshot typically has 3 columns.
    
    Args:
        image: The slot screenshot
        rows: Number of rows in the grid
        cols: Number of columns in the grid
    
    Returns:
        List of (x, y, w, h) tuples for each cell
    """
    h, w = image.shape[:2]
    
    # Calculate cell dimensions
    cell_w = w // cols
    cell_h = h // rows
    
    slots = []
    for row in range(rows):
        for col in range(cols):
            x = col * cell_w
            y = row * cell_h
            slots.append((x, y, cell_w, cell_h))
    
    return slots

# ─── Player Name Extraction ──────────────────────────────────────
def extract_team_from_slot(slot_image, debug_dir=None, slot_idx=0):
    """
    Extract team number and player names from a single cropped slot image.
    
    Args:
        slot_image: Cropped image of one team's slot
        debug_dir: If set, save debug images here
        slot_idx: Index for debug filename
    
    Returns:
        dict with 'slot_number' and 'player_names' list, or None if failed
    """
    # Preprocess for OCR
    processed = preprocess_slot_for_ocr(slot_image)
    
    # Save debug image if requested
    if debug_dir:
        os.makedirs(debug_dir, exist_ok=True)
        cv2.imwrite(os.path.join(debug_dir, f'slot_{slot_idx}_processed.png'), processed)
    
    # Run OCR
    results = ocr_read(processed)
    
    if not results:
        return None
    
    # Extract text lines
    texts = []
    for (bbox, text, conf) in results:
        text = text.strip()
        if text and conf > 0.2:  # Minimum confidence
            texts.append(text)
    
    if not texts:
        return None
    
    # Try to find the team/slot number
    slot_number = None
    player_names = []
    
    for text in texts:
        # Skip common non-name text
        lower = text.lower()
        if any(skip in lower for skip in ['elimination', 'remaining', 'team', '/0']):
            continue
        
        # Check if this text is a number (team slot number)
        stripped_nums = re.sub(r'[^0-9]', '', text)
        if stripped_nums and not slot_number:
            num = int(stripped_nums)
            if 1 <= num <= 30:  # Valid team slot range
                slot_number = num
                # If the text has more than just the number, the rest might be a player name
                remaining = re.sub(r'^[\d\s]+', '', text).strip()
                if remaining and len(remaining) > 2:
                    player_names.append(remaining)
                continue
        
        # Otherwise treat it as a player name (if it has enough characters)
        if len(text) > 1:
            player_names.append(text)
    
    # Limit to 4 players per team
    player_names = player_names[:4]
    
    if not player_names:
        return None
    
    return {
        'slot_number': slot_number,
        'player_names': player_names
    }

import re

# ─── Main Roster Extraction ──────────────────────────────────────
def extract_roster(image_path, debug=True):
    """
    Main function: Extract the full roster from a slot screenshot.
    
    Args:
        image_path: Path to the slot screenshot image
        debug: If True, save debug images
    
    Returns:
        Roster dict ready to save
    """
    log_info(f"Loading image: {image_path}")
    
    image = cv2.imread(image_path)
    if image is None:
        log_error(f"Could not load image: {image_path}")
        return None
    
    h, w = image.shape[:2]
    log_info(f"Image size: {w}x{h}")
    
    # Debug directory
    debug_dir = os.path.join(os.path.dirname(__file__), 'debug') if debug else None
    if debug_dir:
        os.makedirs(debug_dir, exist_ok=True)
    
    # Step 1: Detect slot grid
    log_info("Detecting team slot boxes...")
    slots = detect_slot_grid(image)
    
    if len(slots) < 3:
        log_warn(f"Auto-detection found only {len(slots)} slots. Trying grid split...")
        # Try to figure out grid size from image aspect ratio
        if w > h:  # Landscape
            slots = fallback_grid_split(image, rows=3, cols=3)
        else:
            slots = fallback_grid_split(image, rows=4, cols=2)
    
    log_info(f"Found {len(slots)} slot regions")
    
    # Save debug image with slot boundaries drawn
    if debug_dir:
        debug_img = image.copy()
        for i, (x, y, sw, sh) in enumerate(slots):
            cv2.rectangle(debug_img, (x, y), (x + sw, y + sh), (0, 255, 0), 2)
            cv2.putText(debug_img, f"Slot {i}", (x + 5, y + 20), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
        cv2.imwrite(os.path.join(debug_dir, 'detected_slots.png'), debug_img)
        log_info(f"Debug image saved to {debug_dir}/detected_slots.png")
    
    # Step 2: Process each slot
    log_info("Extracting player names from each slot...")
    teams = []
    
    for i, (x, y, sw, sh) in enumerate(slots):
        # Crop the slot
        slot_crop = image[y:y+sh, x:x+sw]
        
        # Extract team info
        result = extract_team_from_slot(slot_crop, debug_dir, i)
        
        if result and result['player_names']:
            teams.append(result)
            slot_num = result['slot_number'] if result['slot_number'] else '?'
            log_success(f"  Slot {slot_num}: {', '.join(result['player_names'])}")
        else:
            log_warn(f"  Slot region {i}: Could not extract names")
    
    if not teams:
        log_error("No teams were extracted! The image might not be a valid slot screenshot.")
        return None
    
    # Step 3: Build roster
    roster = {
        'teams': []
    }
    
    used_slots = set([t['slot_number'] for t in teams if t['slot_number']])
    fallback_slot = 1
    
    for idx, team_data in enumerate(teams):
        # Determine slot number
        if team_data['slot_number']:
            slot = team_data['slot_number']
        else:
            # Find the next available slot number
            while fallback_slot in used_slots:
                fallback_slot += 1
            slot = fallback_slot
            used_slots.add(slot)
            
        team = {
            'slot': slot,
            'teamId': slot,  # Use slot as teamId
            'players': []
        }
        
        for name in team_data['player_names']:
            team['players'].append({
                'original': name,
                'stripped': strip_special_chars(name)
            })
        
        # Pad to 4 players if less were detected
        while len(team['players']) < 4:
            team['players'].append({
                'original': f"PLAYER_{len(team['players']) + 1}",
                'stripped': f"PLAYER{len(team['players']) + 1}"
            })
        
        roster['teams'].append(team)
    
    return roster

# ─── CLI Entry Point ──────────────────────────────────────────────
def main():
    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"  {Colors.CYAN}BGMI Roster Extractor{Colors.RESET}")
    print(f"  Extract team names from slot screenshots")
    print(f"{Colors.BOLD}{'='*60}{Colors.RESET}\n")
    
    # Get image paths from command line
    if len(sys.argv) > 1:
        image_paths = sys.argv[1:]
    else:
        path_input = input("  Enter path(s) to slot screenshot(s): ").strip().strip('"')
        image_paths = [p.strip().strip('"') for p in path_input.split(' ') if p.strip()]
    
    if not image_paths:
        log_error("No files provided!")
        sys.exit(1)
        
    combined_roster = {'teams': []}
    team_id_counter = 1
    
    for image_path in image_paths:
        if not os.path.exists(image_path):
            log_warn(f"File not found: {image_path}, skipping...")
            continue
            
        log_info(f"Processing: {image_path}")
        roster = extract_roster(image_path)
        
        if roster:
            for team in roster['teams']:
                combined_roster['teams'].append(team)

    if not combined_roster['teams']:
        log_error("Roster extraction failed for all images!")
        sys.exit(1)
        
    # Ensure all teams have unique teamIds across all images
    used_ids = set()
    fallback_id = 1
    
    for team in combined_roster['teams']:
        if team['teamId'] in used_ids:
            # Duplicate ID found (likely two images failed to read slot number and both defaulted to 1, or something similar)
            while fallback_id in used_ids:
                fallback_id += 1
            team['teamId'] = fallback_id
            team['slot'] = fallback_id
            
        used_ids.add(team['teamId'])
    
    # Print summary
    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"  {Colors.GREEN}EXTRACTED ROSTER{Colors.RESET}")
    print(f"{Colors.BOLD}{'='*60}{Colors.RESET}")
    
    for team in combined_roster['teams']:
        slot_str = f"Slot {team['slot']:02d}" if team['slot'] else "Slot ??"
        print(f"\n  {Colors.YELLOW}{slot_str} (Team ID: {team['teamId']}){Colors.RESET}")
        for player in team['players']:
            print(f"    - {player['original']}  ->  {Colors.CYAN}{player['stripped']}{Colors.RESET}")
    
    total_players = sum(len(t['players']) for t in combined_roster['teams'])
    print(f"\n  {Colors.BOLD}Total: {len(combined_roster['teams'])} teams, {total_players} players{Colors.RESET}")
    
    # Auto-save when arguments are passed (e.g. from Node server)
    if len(sys.argv) > 1:
        save_roster(combined_roster)
        log_success(f"Roster saved automatically to {os.path.join(os.path.dirname(__file__), 'roster.json')}")
    else:
        print(f"\n  Save this roster? (y/n): ", end="")
        answer = input().strip().lower()
        
        if answer in ('y', 'yes', ''):
            save_roster(combined_roster)
            log_success(f"Roster saved to {os.path.join(os.path.dirname(__file__), 'roster.json')}")
        else:
            log_info("Roster not saved.")
    
    print(f"\n  {Colors.YELLOW}TIP:{Colors.RESET} If any names are wrong, edit {Colors.CYAN}auto/roster.json{Colors.RESET} manually.")
    print(f"  The 'original' field is for display, 'stripped' is for matching.\n")

if __name__ == '__main__':
    main()
