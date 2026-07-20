"""
BGMI Stats Scanner — Full Debug Pipeline
==========================================
Runs the complete pipeline on a single BGMI screenshot,
saving debug images at every step so you can inspect each stage.
"""

import sys, os, cv2, numpy as np, time

sys.path.insert(0, os.path.dirname(__file__))
from stats_scanner import (
    ImageUpscaler, BGMI_SLOT_COORDS, BGMI_SLOT_COORDS_4X,
    SLOT_NUM_CROP_4X, PLAYER_NAME_COORDS_4X, KILL_COORDS_4X,
    BRIGHTNESS_THRESHOLD, TEMPLATE_FOLDER,
    preprocess_for_template, predict_slot_number,
    check_player_alive, extract_kill_number
)
from utils import log_info, log_success, log_warn, log_error, Colors

# ─── Config ───────────────────────────────────────────────────
INPUT_IMAGE = r"C:\Users\himan\Downloads\download.png"
DEBUG_DIR = os.path.join(os.path.dirname(__file__), "debug", "full_pipeline")

def main():
    os.makedirs(DEBUG_DIR, exist_ok=True)

    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"  {Colors.CYAN}BGMI Stats Scanner — Full Debug Pipeline{Colors.RESET}")
    print(f"{Colors.BOLD}{'='*60}{Colors.RESET}\n")

    # ══════════════════════════════════════════════════════════
    # STEP 1: Load the BGMI window screenshot
    # ══════════════════════════════════════════════════════════
    log_info("STEP 1: Loading BGMI window screenshot...")
    bgmi_crop = cv2.imread(INPUT_IMAGE)
    if bgmi_crop is None:
        log_error(f"Could not load image: {INPUT_IMAGE}")
        sys.exit(1)

    h, w = bgmi_crop.shape[:2]
    log_success(f"Loaded: {w}x{h}")
    cv2.imwrite(os.path.join(DEBUG_DIR, "step1_bgmi_window.png"), bgmi_crop)
    log_info(f"Saved: step1_bgmi_window.png\n")

    # ══════════════════════════════════════════════════════════
    # STEP 2: Upscale with Real-ESRGAN (4x)
    # ══════════════════════════════════════════════════════════
    log_info("STEP 2: Upscaling with Real-ESRGAN (4x)...")
    start = time.time()
    upscaler = ImageUpscaler()
    bgmi_upscaled = upscaler.upscale(bgmi_crop)
    elapsed = time.time() - start

    uh, uw = bgmi_upscaled.shape[:2]
    log_success(f"Upscaled: {w}x{h} -> {uw}x{uh} in {elapsed:.1f}s")
    cv2.imwrite(os.path.join(DEBUG_DIR, "step2_upscaled.png"), bgmi_upscaled)
    log_info(f"Saved: step2_upscaled.png\n")

    # ══════════════════════════════════════════════════════════
    # STEP 3: Crop 9 slots from upscaled image
    # ══════════════════════════════════════════════════════════
    log_info("STEP 3: Cropping 9 slots from upscaled image...")

    slots = []
    for i, (x1, y1, x2, y2) in enumerate(BGMI_SLOT_COORDS_4X):
        x1c, y1c = max(0, x1), max(0, y1)
        x2c, y2c = min(uw, x2), min(uh, y2)
        slot_img = bgmi_upscaled[y1c:y2c, x1c:x2c]
        slots.append(slot_img)

        path = os.path.join(DEBUG_DIR, f"step3_slot{i}.png")
        cv2.imwrite(path, slot_img)
        sh, sw = slot_img.shape[:2]
        log_success(f"  Slot {i}: ({x1},{y1})-({x2},{y2}) -> {sw}x{sh}")

    log_info(f"Saved: step3_slot0.png to step3_slot8.png\n")

    # ══════════════════════════════════════════════════════════
    # STEP 4: Extract slot/team numbers via template matching
    # ══════════════════════════════════════════════════════════
    log_info("STEP 4: Template matching for team numbers...")

    team_ids = []
    for i, slot_img in enumerate(slots):
        ush, usw = slot_img.shape[:2]
        snx1, sny1, snx2, sny2 = SLOT_NUM_CROP_4X
        snx2c = min(usw, int(snx2))
        sny2c = min(ush, int(sny2))
        num_crop = slot_img[int(sny1):sny2c, int(snx1):snx2c]

        path = os.path.join(DEBUG_DIR, f"step4_slot{i}_numcrop.png")
        cv2.imwrite(path, num_crop)

        team_id, confidence = predict_slot_number(num_crop, TEMPLATE_FOLDER)
        team_ids.append(team_id)

        if team_id is not None:
            log_success(f"  Slot {i}: Team {team_id} (confidence: {confidence:.2%})")
        else:
            log_warn(f"  Slot {i}: No match (confidence: {confidence:.2%})")

    log_info(f"Saved: step4_slot0_numcrop.png to step4_slot8_numcrop.png\n")

    # ══════════════════════════════════════════════════════════
    # STEP 5: Check player alive/dead (brightness)
    # ══════════════════════════════════════════════════════════
    log_info("STEP 5: Checking player alive/dead status (brightness)...")

    all_alive = []
    for i, slot_img in enumerate(slots):
        ush, usw = slot_img.shape[:2]
        players_alive = []

        for pi, (px1, py1, px2, py2) in enumerate(PLAYER_NAME_COORDS_4X):
            px1c, py1c = max(0, int(px1)), max(0, int(py1))
            px2c, py2c = min(usw, int(px2)), min(ush, int(py2))
            name_crop = slot_img[py1c:py2c, px1c:px2c]

            if name_crop.size == 0:
                log_warn(f"  Slot {i} Player {pi}: EMPTY crop (slot too small)")
                players_alive.append(False)
                continue

            path = os.path.join(DEBUG_DIR, f"step5_slot{i}_player{pi}.png")
            cv2.imwrite(path, name_crop)

            alive = check_player_alive(name_crop)
            players_alive.append(alive)

        all_alive.append(players_alive)
        alive_count = sum(1 for a in players_alive if a)
        status = " ".join(["ALIVE" if a else "DEAD" for a in players_alive])
        tid = team_ids[i] if team_ids[i] else "?"
        log_info(f"  Slot {i} (Team {tid}): {status}  ({alive_count}/4 alive)")

    log_info(f"Saved: step5_slot*_player*.png\n")

    # ══════════════════════════════════════════════════════════
    # STEP 6: Extract kill numbers (OCR)
    # ══════════════════════════════════════════════════════════
    log_info("STEP 6: Extracting kill numbers via OCR...")
    log_info("Loading OCR engine (first time takes ~30s)...")

    all_finishes = []
    for i, slot_img in enumerate(slots):
        ush, usw = slot_img.shape[:2]
        total_kills = 0

        for ki, (kx1, ky1, kx2, ky2) in enumerate(KILL_COORDS_4X):
            kx1c, ky1c = max(0, int(kx1)), max(0, int(ky1))
            kx2c, ky2c = min(usw, int(kx2)), min(ush, int(ky2))
            kill_crop = slot_img[ky1c:ky2c, kx1c:kx2c]

            if kill_crop.size == 0:
                continue

            path = os.path.join(DEBUG_DIR, f"step6_slot{i}_kill{ki}.png")
            cv2.imwrite(path, kill_crop)

            kills = extract_kill_number(kill_crop)
            total_kills += kills

        all_finishes.append(total_kills)
        tid = team_ids[i] if team_ids[i] else "?"
        log_success(f"  Slot {i} (Team {tid}): {total_kills} total finishes")

    log_info(f"Saved: step6_slot*_kill*.png\n")

    # ══════════════════════════════════════════════════════════
    # FINAL SUMMARY
    # ══════════════════════════════════════════════════════════
    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"  {Colors.GREEN}FINAL RESULTS{Colors.RESET}")
    print(f"{Colors.BOLD}{'='*60}{Colors.RESET}\n")

    print(f"  {'Slot':<6} {'Team':<8} {'Alive':<18} {'Finishes':<10}")
    print(f"  {'-'*6} {'-'*8} {'-'*18} {'-'*10}")

    for i in range(9):
        tid = team_ids[i] if team_ids[i] else "?"
        alive_str = " ".join(["ALIVE" if a else "DEAD" for a in all_alive[i]])
        alive_count = sum(1 for a in all_alive[i] if a)
        print(f"  {i:<6} {str(tid):<8} {alive_str} ({alive_count}/4)   {all_finishes[i]}")

    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}")
    print(f"  All debug images saved to: {DEBUG_DIR}")
    print(f"{Colors.BOLD}{'='*60}{Colors.RESET}\n")

if __name__ == "__main__":
    main()
