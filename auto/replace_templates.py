"""Replace template images with upscaled + binary versions."""
import os, shutil, cv2

SOURCE_DIR = os.path.join(os.path.dirname(__file__), "debug", "template_test")
TEMPLATE_FOLDER = r"C:\Users\himan\Pictures\template"

# Backup original templates first
backup_dir = TEMPLATE_FOLDER + "_backup"
if not os.path.exists(backup_dir):
    shutil.copytree(TEMPLATE_FOLDER, backup_dir)
    print(f"Backed up originals to: {backup_dir}")
else:
    print(f"Backup already exists at: {backup_dir}")

# Replace with upscaled binary versions
count = 0
for fname in sorted(os.listdir(SOURCE_DIR)):
    if fname.endswith("_4_binary_upscaled.png"):
        # Extract the number: "05_4_binary_upscaled.png" -> "05"
        num = fname.split("_")[0]
        src = os.path.join(SOURCE_DIR, fname)
        dst = os.path.join(TEMPLATE_FOLDER, f"{num}.png")

        # Remove old file (could be .jpeg or .png)
        for ext in ['.png', '.jpeg', '.jpg']:
            old = os.path.join(TEMPLATE_FOLDER, f"{num}{ext}")
            if os.path.exists(old):
                os.remove(old)

        shutil.copy2(src, dst)
        img = cv2.imread(dst)
        h, w = img.shape[:2]
        print(f"  {num}.png -> {w}x{h}")
        count += 1

print(f"\nReplaced {count} templates in {TEMPLATE_FOLDER}")
print("Originals backed up in:", backup_dir)
