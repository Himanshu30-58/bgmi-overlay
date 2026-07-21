"""Restore original templates and replace 05-13 with scanner binary crops."""
import os, shutil, cv2
import numpy as np

TEMPLATE_FOLDER = r"C:\Users\himan\Pictures\template"
BACKUP_FOLDER = r"C:\Users\himan\Pictures\template_backup"
CROP_DIR = os.path.join(os.path.dirname(__file__), "debug", "full_pipeline")

# Step 1: Restore originals from backup
print("Step 1: Restoring original templates from backup...")
for fname in os.listdir(BACKUP_FOLDER):
    src = os.path.join(BACKUP_FOLDER, fname)
    dst = os.path.join(TEMPLATE_FOLDER, fname)
    shutil.copy2(src, dst)
    print(f"  Restored: {fname}")

# Remove any .png files that were created during our binary replacement
# (originals might have been .jpeg but we saved as .png)
for fname in os.listdir(TEMPLATE_FOLDER):
    name, ext = os.path.splitext(fname)
    if ext == '.png':
        # Check if a jpeg version exists in backup
        for bext in ['.jpeg', '.jpg']:
            if os.path.exists(os.path.join(BACKUP_FOLDER, name + bext)):
                # Original was jpeg, remove our .png version
                png_path = os.path.join(TEMPLATE_FOLDER, fname)
                if not os.path.exists(os.path.join(BACKUP_FOLDER, fname)):
                    os.remove(png_path)
                    print(f"  Removed extra: {fname}")

print(f"\nRestored {len(os.listdir(BACKUP_FOLDER))} original templates")

# Step 2: Replace 05-13 with binary crops from debug pipeline
print("\nStep 2: Replacing 05-13 with scanner binary crops...")

# Preprocess function (same as stats_scanner.py)
def preprocess_for_template(img):
    if len(img.shape) == 3:
        gray = np.max(img, axis=2)
    else:
        gray = img
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binary

# The crops are step4_slot0_numcrop.png through step4_slot8_numcrop.png
# These correspond to teams 05-13 (slot 0 = team 5, slot 1 = team 6, etc.)
for slot_idx in range(9):
    team_num = slot_idx + 5  # 0->5, 1->6, ..., 8->13
    crop_file = os.path.join(CROP_DIR, f"step4_slot{slot_idx}_numcrop.png")
    
    if not os.path.exists(crop_file):
        print(f"  [SKIP] Crop not found: {crop_file}")
        continue
    
    crop = cv2.imread(crop_file)
    binary = preprocess_for_template(crop)
    
    # Remove old template (could be .png, .jpeg, .jpg)
    for ext in ['.png', '.jpeg', '.jpg']:
        old_path = os.path.join(TEMPLATE_FOLDER, f"{team_num:02d}{ext}")
        if os.path.exists(old_path):
            os.remove(old_path)
    
    # Save binary crop as new template
    dst = os.path.join(TEMPLATE_FOLDER, f"{team_num:02d}.png")
    cv2.imwrite(dst, binary)
    h, w = binary.shape[:2]
    print(f"  {team_num:02d}.png: {w}x{h} (from slot {slot_idx} binary crop)")

print("\nDone! Templates 05-13 now match scanner output exactly.")
print(f"Template folder: {TEMPLATE_FOLDER}")
