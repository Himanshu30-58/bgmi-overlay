"""
BGMI Overall Stats Scanner - Physical Cropping & Difference Tracking
=====================================================================
Flow:
  1. Screenshot desktop every N seconds
  2. Crop to BGMI window (bgmi_windows from config.json)
  3. Upscale the ENTIRE BGMI crop 4x (ONE upscale)
  4. Crop 9 slots from the UPSCALED image
  5. For each upscaled slot:
     a. Extract slot/team number via template matching
     b. Check player name brightness → alive or dead
     c. Crop kills column → OCR → sum finishes
  6. Compare with previous records, send only changes to server
"""

import sys
import os
import time
import json
import re
import cv2
import numpy as np
import mss
import argparse

sys.path.insert(0, os.path.dirname(__file__))
from utils import (
    load_config, log_info, log_warn, log_error, log_success, Colors
)
from killfeed import WebSocketClient, get_ocr_reader

# ═══════════════════════════════════════════════════════════════
# COORDINATES (all provided by user)
# ═══════════════════════════════════════════════════════════════

# 9 slot positions within the ORIGINAL BGMI window crop
BGMI_SLOT_COORDS = [
    (1,  1, 218, 128),   # Slot 0
    (291, 1, 507, 128),   # Slot 1
    (579, 1, 797, 128),   # Slot 2
    (1,  145, 218, 278),   # Slot 3
    (291, 145, 507, 278),   # Slot 4
    (579, 145, 797, 278),   # Slot 5
    (1,  291, 218, 424),   # Slot 6
    (291, 291, 507, 424),   # Slot 7
    (579, 291, 797, 424),   # Slot 8
]

# Same slots but ×4 for the upscaled BGMI image
BGMI_SLOT_COORDS_4X = [(x1*4, y1*4, x2*4, y2*4) for x1, y1, x2, y2 in BGMI_SLOT_COORDS]

# Slot number crop within the ORIGINAL slot (×4 for upscaled)
SLOT_NUM_CROP_ORIG = (6, 0, 41, 37)
SLOT_NUM_CROP_4X = (6*4, 0, 42*4, 37*4)  # (24, 0, 168, 148)

# Player name regions within the 4x UPSCALED slot image
PLAYER_NAME_COORDS_4X = [
    (156, 40,  580, 120),   # Player 1 (39*4, 10*4, 145*4, 30*4)
    (156, 164, 580, 244),   # Player 2 (39*4, 41*4, 145*4, 61*4)
    (156, 284, 580, 364),   # Player 3 (39*4, 71*4, 145*4, 91*4)
    (156, 408, 580, 488),   # Player 4 (39*4, 102*4, 145*4, 122*4)
]

# Kill number regions within the 4x UPSCALED slot image
KILL_COORDS_4X = [
    (818, 37,  860, 120),   # Player 1 kills (205*4, 10*4, 214*4, 30*4)
    (818, 164, 860, 244),   # Player 2 kills (205*4, 41*4, 214*4, 61*4)
    (818, 284, 860, 364),   # Player 3 kills (205*4, 71*4, 214*4, 91*4)
    (818, 408, 860, 488),   # Player 4 kills (205*4, 102*4, 214*4, 122*4)
]

BRIGHTNESS_THRESHOLD = 150  # Above = alive (white), below = dead (gray)

# Template folder for slot number matching
TEMPLATE_FOLDER = r"C:\Users\himan\Pictures\template"

# ═══════════════════════════════════════════════════════════════
# TEMPLATE MATCHING (Slot Number Extraction)
# ═══════════════════════════════════════════════════════════════

def preprocess_for_template(img):
    """Convert image to binary. Uses max(R,G,B) to preserve colored text on dark backgrounds."""
    if len(img.shape) == 3:
        # Use max of B,G,R channels — any colored text becomes bright
        gray = np.max(img, axis=2)
    else:
        gray = img
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binary

def predict_slot_number(crop, template_folder):
    """
    Match a slot number crop against saved templates.
    Returns (slot_number, confidence) or (None, 0) if no match.
    """
    if not os.path.exists(template_folder):
        return None, 0

    query = preprocess_for_template(crop)
    best_score = float("inf")
    best_slot = None

    for file in os.listdir(template_folder):
        if not file.lower().endswith((".png", ".jpg", ".jpeg")):
            continue

        template_path = os.path.join(template_folder, file)
        template = cv2.imread(template_path)
        if template is None:
            continue

        template = preprocess_for_template(template)

        # Resize template to match query size
        template = cv2.resize(template, (query.shape[1], query.shape[0]),
                              interpolation=cv2.INTER_LINEAR)

        diff = cv2.absdiff(query, template)
        score = np.sum(diff)

        if score < best_score:
            best_score = score
            best_slot = os.path.splitext(file)[0]

    if best_slot is None:
        return None, 0

    max_score = query.shape[0] * query.shape[1] * 255
    confidence = 1 - best_score / max_score

    try:
        return int(best_slot), confidence
    except ValueError:
        return None, 0

# ═══════════════════════════════════════════════════════════════
# BRIGHTNESS CHECK (Player Alive/Dead)
# ═══════════════════════════════════════════════════════════════

def check_player_alive(crop):
    """
    Check if a player name crop has bright (white) text = alive,
    or dim (gray) text = dead. Ignores black background pixels.
    """
    if len(crop.shape) == 3:
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    else:
        gray = crop

    mask = gray > 20

    if np.sum(mask) == 0:
        return False

    brightness = np.mean(gray[mask])
    return bool(brightness > BRIGHTNESS_THRESHOLD)

# ═══════════════════════════════════════════════════════════════
# KILL NUMBER EXTRACTION (OCR on small crop)
# ═══════════════════════════════════════════════════════════════

def extract_kill_number(crop):
    """
    Run OCR on a small crop containing just the kill number digit(s).
    Returns the integer value, or 0 if nothing found.
    Includes fallback for '1' which is too thin for EasyOCR.
    """
    if len(crop.shape) == 3:
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    else:
        gray = crop
    enhanced = cv2.convertScaleAbs(gray, alpha=1.5, beta=10)

    reader = get_ocr_reader()
    results = reader.readtext(enhanced, detail=0, paragraph=False)

    for text in results:
        cleaned = re.sub(r'[^0-9]', '', text.strip())
        if cleaned:
            val = int(cleaned)
            if val <= 45:  # Sanity cap
                return val

    # Fallback: detect thin "1" that EasyOCR misses
    # "1" is a thin vertical line (bbox width 4-16px, varies by team color/position)
    # "0" is a wide rectangle (bbox width 19-34px)
    _, binary = cv2.threshold(gray, 100, 255, cv2.THRESH_BINARY)
    coords = np.where(binary > 0)
    if len(coords[0]) > 0:
        min_x, max_x = coords[1].min(), coords[1].max()
        bbox_w = max_x - min_x + 1
        if bbox_w <= 17:  # Thin vertical line = "1"
            return 1

    return 0

# ═══════════════════════════════════════════════════════════════
# IMAGE UPSCALER
# ═══════════════════════════════════════════════════════════════

class ImageUpscaler:
    """Handles 4x image upscaling using Real-ESRGAN."""

    def __init__(self):
        import torch
        import torchvision
        try:
            import torchvision.transforms.functional_tensor
        except ImportError:
            try:
                from torchvision.transforms import functional as F
                sys.modules['torchvision.transforms.functional_tensor'] = F
            except ImportError:
                pass

        from realesrgan.utils import RealESRGANer
        from basicsr.archs.rrdbnet_arch import RRDBNet

        weights_path = os.path.join(os.path.dirname(__file__), 'RealESRGAN_x4plus.pth')
        if not os.path.exists(weights_path):
            raise FileNotFoundError(f"RealESRGAN_x4plus.pth not found in {os.path.dirname(__file__)}")

        device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        model_arch = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=64,
                             num_block=23, num_grow_ch=32, scale=4)

        self.upsampler = RealESRGANer(
            scale=4, model_path=weights_path, model=model_arch,
            tile=0, tile_pad=10, pre_pad=0,
            half=True if torch.cuda.is_available() else False,
            device=device
        )
        self.method = f"Real-ESRGAN ({device})"
        log_success(f"Image upscaler: Real-ESRGAN on {device}")

    def upscale(self, img):
        """Upscale image 4x using Real-ESRGAN."""
        output, _ = self.upsampler.enhance(img, outscale=4)
        return output

# ═══════════════════════════════════════════════════════════════
# MAIN SCANNER
# ═══════════════════════════════════════════════════════════════

class StatsScanner:
    def __init__(self, config, ws_client, scan_interval=2):
        self.config = config
        self.ws = ws_client
        self.scan_interval = scan_interval
        self.scan_count = 0

        # Previous records: {team_id: {'finishes': N, 'alive': [bool x4]}}
        self.team_records = {}

        # BGMI window coordinates (from config.json)
        bgmi_windows = config.get('bgmi_windows', {})
        self.bgmi_coords = bgmi_windows.get('bgmi1')
        if not self.bgmi_coords:
            log_error("No bgmi1 found in bgmi_windows in config.json!")
            sys.exit(1)

        # Debug folder
        self.debug_dir = os.path.join(os.path.dirname(__file__), 'debug')
        os.makedirs(self.debug_dir, exist_ok=True)

        # Image upscaler
        log_info("Initializing image upscaler...")
        self.upscaler = ImageUpscaler()
        log_info(f"Upscale method: {self.upscaler.method}")

        # Check templates
        if os.path.exists(TEMPLATE_FOLDER):
            templates = [f for f in os.listdir(TEMPLATE_FOLDER)
                         if f.lower().endswith(('.png', '.jpg', '.jpeg'))]
            log_info(f"Loaded {len(templates)} slot number templates from {TEMPLATE_FOLDER}")
        else:
            log_error(f"Template folder not found: {TEMPLATE_FOLDER}")
            sys.exit(1)

        log_info(f"BGMI window: ({self.bgmi_coords['x1']},{self.bgmi_coords['y1']}) "
                 f"to ({self.bgmi_coords['x2']},{self.bgmi_coords['y2']})")
        log_info(f"Scan interval: {self.scan_interval}s")

    def scan_screen(self):
        """Step 1: Take one screenshot of the full desktop."""
        with mss.mss() as sct:
            monitor = sct.monitors[1]
            frame = np.array(sct.grab(monitor))
            if frame.shape[2] == 4:
                frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
            return frame

    def crop_bgmi_window(self, frame):
        """Step 2: Crop to just the BGMI window from full desktop."""
        c = self.bgmi_coords
        h, w = frame.shape[:2]
        x1 = max(0, c['x1'])
        y1 = max(0, c['y1'])
        x2 = min(w, c['x2'])
        y2 = min(h, c['y2'])
        return frame[y1:y2, x1:x2]

    def process_all_slots(self, bgmi_crop):
        """
        Steps 3-5: Upscale BGMI crop once, then crop and analyze each slot.
        """
        # ──── Step 3: Upscale the ENTIRE BGMI crop ONCE ────
        bgmi_upscaled = self.upscaler.upscale(bgmi_crop)
        uh, uw = bgmi_upscaled.shape[:2]

        if self.scan_count == 1:
            cv2.imwrite(os.path.join(self.debug_dir, 'bgmi_upscaled.png'), bgmi_upscaled)

        # ──── Step 4: Crop 9 slots from UPSCALED image ────
        results = []

        for slot_idx, (x1, y1, x2, y2) in enumerate(BGMI_SLOT_COORDS_4X):
            x1c, y1c = max(0, x1), max(0, y1)
            x2c, y2c = min(uw, x2), min(uh, y2)
            upscaled_slot = bgmi_upscaled[y1c:y2c, x1c:x2c]

            if upscaled_slot.size == 0:
                continue

            ush, usw = upscaled_slot.shape[:2]

            if self.scan_count == 1:
                cv2.imwrite(os.path.join(self.debug_dir, f'slot{slot_idx}_4x.png'), upscaled_slot)

            # ──── Step 5a: Extract Team Number (template matching) ────
            snx1, sny1, snx2, sny2 = SLOT_NUM_CROP_4X
            snx2c = min(usw, int(snx2))
            sny2c = min(ush, int(sny2))
            num_crop = upscaled_slot[int(sny1):sny2c, int(snx1):snx2c]

            if num_crop.size == 0:
                continue

            if self.scan_count == 1:
                cv2.imwrite(os.path.join(self.debug_dir, f'slot{slot_idx}_numcrop.png'), num_crop)

            team_id, confidence = predict_slot_number(num_crop, TEMPLATE_FOLDER)

            if team_id is None or confidence < 0.5:
                if self.scan_count <= 3:
                    log_warn(f"Slot {slot_idx}: Template match failed (conf={confidence:.2f})")
                continue

            # ──── Step 5b: Check Player Brightness (alive/dead) ────
            players_alive = []
            for px1, py1, px2, py2 in PLAYER_NAME_COORDS_4X:
                px1c, py1c = max(0, int(px1)), max(0, int(py1))
                px2c, py2c = min(usw, int(px2)), min(ush, int(py2))
                name_crop = upscaled_slot[py1c:py2c, px1c:px2c]

                if name_crop.size == 0:
                    players_alive.append(False)
                else:
                    players_alive.append(check_player_alive(name_crop))

            # ──── Step 5c: Extract Kills (OCR on kill column) ────
            total_finishes = 0
            for ki, (kx1, ky1, kx2, ky2) in enumerate(KILL_COORDS_4X):
                kx1c, ky1c = max(0, int(kx1)), max(0, int(ky1))
                kx2c, ky2c = min(usw, int(kx2)), min(ush, int(ky2))
                kill_crop = upscaled_slot[ky1c:ky2c, kx1c:kx2c]

                if kill_crop.size == 0:
                    continue

                if self.scan_count == 1:
                    cv2.imwrite(os.path.join(self.debug_dir,
                                f'slot{slot_idx}_kill{ki}.png'), kill_crop)

                kills = extract_kill_number(kill_crop)
                total_finishes += kills

            results.append({
                'teamId': team_id,
                'finishes': total_finishes,
                'players_alive': players_alive
            })

        return results

    def run_loop(self):
        log_info("Starting scanner...")
        log_info("Press Ctrl+C to stop.\n")

        while True:
            try:
                # Step 1: Screenshot
                frame = self.scan_screen()
                self.scan_count += 1

                # Step 2: Crop BGMI window
                bgmi_crop = self.crop_bgmi_window(frame)

                if self.scan_count == 1:
                    cv2.imwrite(os.path.join(self.debug_dir, 'bgmi_window.png'), bgmi_crop)
                    log_info("Saved debug images to auto/debug/")

                # Steps 3-5: Upscale, crop slots, analyze
                slot_results = self.process_all_slots(bgmi_crop)

                # Step 6: Compare with previous records, push changes
                bulk_update = []

                for result in slot_results:
                    tid = result['teamId']
                    new_finishes = result['finishes']
                    new_alive = result['players_alive']

                    prev = self.team_records.get(tid, {
                        'finishes': 0,
                        'alive': [True, True, True, True]
                    })

                    needs_update = False

                    # Finishes increased?
                    if new_finishes > prev['finishes']:
                        diff = new_finishes - prev['finishes']
                        log_success(f"Team {tid}: +{diff} finishes! (total: {new_finishes})")
                        needs_update = True

                    # Player status changed?
                    if new_alive != prev['alive']:
                        needs_update = True
                        alive_count = sum(1 for a in new_alive if a)
                        log_info(f"Team {tid}: {alive_count}/4 players alive")

                    if needs_update:
                        self.team_records[tid] = {
                            'finishes': new_finishes,
                            'alive': new_alive
                        }
                        bulk_update.append(result)

                if bulk_update:
                    success = self.ws.send({
                        'type': 'bulkStatsUpdate',
                        'teams': bulk_update
                    })
                    if success:
                        teams_str = ", ".join(
                            [f"T{t['teamId']}({t['finishes']}k)" for t in bulk_update])
                        log_success(f"[Scan #{self.scan_count}] Updated: {teams_str}")

                time.sleep(self.scan_interval)

            except KeyboardInterrupt:
                log_info("Stopping scanner...")
                break
            except Exception as e:
                log_error(f"Error in scan loop: {e}")
                import traceback
                traceback.print_exc()
                time.sleep(3)

    def create_templates(self):
        """Utility: capture one frame, upscale, crop all slot number regions, save for labeling."""
        log_info("Creating template images from current screen...")

        frame = self.scan_screen()
        bgmi_crop = self.crop_bgmi_window(frame)
        bgmi_upscaled = self.upscaler.upscale(bgmi_crop)
        uh, uw = bgmi_upscaled.shape[:2]

        output_dir = os.path.join(self.debug_dir, 'template_crops')
        os.makedirs(output_dir, exist_ok=True)

        for slot_idx, (x1, y1, x2, y2) in enumerate(BGMI_SLOT_COORDS_4X):
            x1c, y1c = max(0, x1), max(0, y1)
            x2c, y2c = min(uw, x2), min(uh, y2)
            upscaled_slot = bgmi_upscaled[y1c:y2c, x1c:x2c]

            snx1, sny1, snx2, sny2 = SLOT_NUM_CROP_4X
            ush, usw = upscaled_slot.shape[:2]
            num_crop = upscaled_slot[int(sny1):min(ush,int(sny2)), int(snx1):min(usw,int(snx2))]

            path = os.path.join(output_dir, f'slot_{slot_idx}_num.png')
            cv2.imwrite(path, num_crop)

        cv2.imwrite(os.path.join(output_dir, 'bgmi_upscaled.png'), bgmi_upscaled)

        log_success(f"Saved 9 slot number crops to: {output_dir}")
        log_info("Copy each to C:\\Users\\himan\\Pictures\\template\\ renamed as {team_number}.png")

# ═══════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description='BGMI Stats Scanner')
    parser.add_argument('--interval', type=float, default=2,
                        help='Scan interval in seconds (default: 2)')
    parser.add_argument('--create-templates', action='store_true',
                        help='Capture slot number crops for template creation')
    args = parser.parse_args()

    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"  {Colors.CYAN}BGMI Stats Scanner (Physical Cropping){Colors.RESET}")
    print(f"{Colors.BOLD}{'='*60}{Colors.RESET}\n")

    config = load_config()
    server_url = config.get('server_url', 'ws://localhost:3000')

    ws_client = WebSocketClient(server_url)

    if args.create_templates:
        scanner = StatsScanner(config, ws_client, scan_interval=args.interval)
        scanner.create_templates()
        return

    if not ws_client.connect():
        log_error("Make sure the Node.js server is running!")
        sys.exit(1)

    scanner = StatsScanner(config, ws_client, scan_interval=args.interval)
    scanner.run_loop()

if __name__ == '__main__':
    main()
