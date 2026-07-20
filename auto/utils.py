"""
BGMI Auto-Detection — Shared Utilities
=======================================
Common functions used by roster_ocr.py, killfeed.py, and calibrate.py
"""

import re
import json
import os
from difflib import SequenceMatcher

# ─── Config Loading ───────────────────────────────────────────────
CONFIG_PATH = os.path.join(os.path.dirname(__file__), 'config.json')
ROSTER_PATH = os.path.join(os.path.dirname(__file__), 'roster.json')

def load_config():
    """Load configuration from config.json"""
    with open(CONFIG_PATH, 'r') as f:
        return json.load(f)

def save_config(config):
    """Save configuration to config.json"""
    with open(CONFIG_PATH, 'w') as f:
        json.dump(config, f, indent=2)

def load_roster():
    """Load the roster from roster.json"""
    if not os.path.exists(ROSTER_PATH):
        print("[ERROR] roster.json not found! Run roster_ocr.py first.")
        return None
    with open(ROSTER_PATH, 'r') as f:
        return json.load(f)

def save_roster(roster):
    """Save the roster to roster.json"""
    with open(ROSTER_PATH, 'w') as f:
        json.dump(roster, f, indent=2, ensure_ascii=False)

# ─── Text Processing ─────────────────────────────────────────────
def strip_special_chars(name):
    """
    Remove all non-alphanumeric characters from a name and uppercase it.
    This is used for fuzzy matching — we don't care about symbols.
    
    Examples:
        'GODL≠Suresh'  → 'GODLSURESH'
        '«REUXO»'      → 'REUXO'
        'KGNxPYTHON'   → 'KGNXPYTHON'
        '9TH ᵉ MEᵉ HU' → '9THMEHU'
    """
    # Keep only ASCII letters and digits
    cleaned = re.sub(r'[^a-zA-Z0-9]', '', name)
    return cleaned.upper()

def fuzzy_match(name, roster, threshold=65):
    """
    Find the best matching player in the roster for a given name.
    Uses SequenceMatcher for fuzzy string comparison.
    
    Args:
        name: The name read from the kill feed (already stripped)
        roster: The roster dict from roster.json
        threshold: Minimum similarity percentage to consider a match
    
    Returns:
        dict with 'team_id', 'player_index', 'original_name', 'confidence'
        or None if no match found
    """
    best_match = None
    best_score = 0
    
    stripped_name = strip_special_chars(name)
    
    if not stripped_name:
        return None
    
    for team in roster['teams']:
        for idx, player in enumerate(team['players']):
            score = SequenceMatcher(
                None, 
                stripped_name, 
                player['stripped']
            ).ratio() * 100
            
            if score > best_score and score >= threshold:
                best_score = score
                best_match = {
                    'team_id': team['teamId'],
                    'slot': team['slot'],
                    'player_index': idx,
                    'original_name': player['original'],
                    'confidence': round(score, 1)
                }
    
    return best_match

def build_lookup_table(roster):
    """
    Build a fast lookup dictionary from the roster.
    Maps stripped player names directly to their team info.
    """
    lookup = {}
    for team in roster['teams']:
        for idx, player in enumerate(team['players']):
            lookup[player['stripped']] = {
                'team_id': team['teamId'],
                'slot': team['slot'],
                'player_index': idx,
                'original_name': player['original']
            }
    return lookup

def fast_lookup(name, lookup_table, roster, threshold=65):
    """
    Try exact match first (O(1) speed), fall back to fuzzy match.
    
    Args:
        name: Raw name from kill feed
        lookup_table: Pre-built lookup dict from build_lookup_table()
        roster: Full roster for fuzzy matching fallback
        threshold: Fuzzy match threshold
    
    Returns:
        Match dict or None
    """
    stripped = strip_special_chars(name)
    
    if not stripped:
        return None
    
    # Try exact match first (instant)
    if stripped in lookup_table:
        result = lookup_table[stripped].copy()
        result['confidence'] = 100.0
        return result
    
    # Fall back to fuzzy match
    return fuzzy_match(name, roster, threshold)

# ─── Image Processing ────────────────────────────────────────────
def preprocess_for_ocr(image):
    """
    Preprocess an image for better OCR accuracy.
    Works on the kill feed text which is white/light on dark background.
    
    Args:
        image: numpy array (BGR format from OpenCV)
    
    Returns:
        Processed image ready for OCR
    """
    import cv2
    import numpy as np
    
    # Convert to grayscale
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    
    # Invert (make text dark on white background — OCR works better this way)
    inverted = cv2.bitwise_not(gray)
    
    # Increase contrast
    # CLAHE (Contrast Limited Adaptive Histogram Equalization)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(inverted)
    
    # Threshold to make text crisp black on white
    _, thresh = cv2.threshold(enhanced, 140, 255, cv2.THRESH_BINARY)
    
    # Slight denoise
    denoised = cv2.fastNlMeansDenoising(thresh, None, 10, 7, 21)
    
    return denoised

def preprocess_slot_for_ocr(image):
    """
    Preprocess a slot screenshot crop for OCR.
    Slot screenshots have white text on dark colored backgrounds.
    
    Args:
        image: numpy array (BGR format from OpenCV)
    
    Returns:
        Processed image ready for OCR
    """
    import cv2
    import numpy as np
    
    # Convert to grayscale
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    
    # Boost contrast significantly
    alpha = 2.0  # Contrast control
    beta = 0     # Brightness control
    adjusted = cv2.convertScaleAbs(gray, alpha=alpha, beta=beta)
    
    # Threshold — text is light, background is dark
    _, thresh = cv2.threshold(adjusted, 150, 255, cv2.THRESH_BINARY)
    
    # Scale up 2x for better OCR on small text
    h, w = thresh.shape
    scaled = cv2.resize(thresh, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)
    
    return scaled

# ─── Logging ──────────────────────────────────────────────────────
class Colors:
    """ANSI color codes for terminal output"""
    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    MAGENTA = '\033[95m'
    CYAN = '\033[96m'
    WHITE = '\033[97m'
    BOLD = '\033[1m'
    RESET = '\033[0m'

def log_kill(attacker_name, attacker_team, victim_name, victim_team, action, confidence_a, confidence_v):
    """Pretty print a detected kill/knock event"""
    action_color = Colors.RED if action == 'KILLED' else Colors.YELLOW
    action_symbol = '[KILL]' if action == 'KILLED' else '[KNOCK]'
    
    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"  {action_symbol} {action_color}{action}{Colors.RESET}")
    print(f"  {Colors.GREEN}{attacker_name}{Colors.RESET} (Team {attacker_team}, {confidence_a}% match)")
    print(f"    ->  {Colors.RED}{victim_name}{Colors.RESET} (Team {victim_team}, {confidence_v}% match)")
    print(f"{Colors.BOLD}{'='*60}{Colors.RESET}")

def log_info(message):
    print(f"  {Colors.CYAN}[INFO]{Colors.RESET} {message}")

def log_warn(message):
    print(f"  {Colors.YELLOW}[WARN]{Colors.RESET} {message}")

def log_error(message):
    print(f"  {Colors.RED}[ERROR]{Colors.RESET} {message}")

def log_success(message):
    print(f"  {Colors.GREEN}[OK]{Colors.RESET} {message}")
