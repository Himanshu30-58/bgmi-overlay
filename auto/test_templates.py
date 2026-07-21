"""
Test: Enhance and preprocess all template images
=================================================
1. Load each template from the template folder
2. Upscale with Real-ESRGAN (same as scanner does to slot crops)
3. Preprocess to black and white (Otsu threshold)
4. Save both versions for comparison
"""

import sys, os, cv2, numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from stats_scanner import ImageUpscaler, preprocess_for_template

TEMPLATE_FOLDER = r"C:\Users\himan\Pictures\template"
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "debug", "template_test")

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # List all templates
    templates = sorted([f for f in os.listdir(TEMPLATE_FOLDER) if f.lower().endswith(('.png', '.jpg', '.jpeg'))])
    print(f"Found {len(templates)} templates in {TEMPLATE_FOLDER}\n")

    # Init upscaler
    print("Initializing Real-ESRGAN...")
    upscaler = ImageUpscaler()
    print(f"Upscaler: {upscaler.method}\n")

    # Also load a sample cropped slot number from the last debug run
    sample_crop_dir = os.path.join(os.path.dirname(__file__), "debug", "full_pipeline")
    sample_crops = sorted([f for f in os.listdir(sample_crop_dir) if f.startswith("step4_slot") and f.endswith("_numcrop.png")])

    # Process each template
    print("=" * 60)
    print("  PROCESSING TEMPLATES")
    print("=" * 60)

    for fname in templates:
        path = os.path.join(TEMPLATE_FOLDER, fname)
        img = cv2.imread(path)
        if img is None:
            print(f"  [SKIP] {fname}: Could not load")
            continue

        h, w = img.shape[:2]

        # Step 1: Upscale with Real-ESRGAN
        upscaled = upscaler.upscale(img)
        uh, uw = upscaled.shape[:2]

        # Step 2: Preprocess to binary (same as matcher does)
        binary_original = preprocess_for_template(img)
        binary_upscaled = preprocess_for_template(upscaled)

        # Save all versions
        name = os.path.splitext(fname)[0]
        cv2.imwrite(os.path.join(OUTPUT_DIR, f"{name}_1_original.png"), img)
        cv2.imwrite(os.path.join(OUTPUT_DIR, f"{name}_2_upscaled.png"), upscaled)
        cv2.imwrite(os.path.join(OUTPUT_DIR, f"{name}_3_binary_original.png"), binary_original)
        cv2.imwrite(os.path.join(OUTPUT_DIR, f"{name}_4_binary_upscaled.png"), binary_upscaled)

        print(f"  {fname}: {w}x{h} -> upscaled {uw}x{uh} -> binary saved")

    # Process sample crops from debug pipeline for comparison
    print(f"\n{'=' * 60}")
    print("  PROCESSING SAMPLE SLOT CROPS (from debug pipeline)")
    print("=" * 60)

    for fname in sample_crops:
        path = os.path.join(sample_crop_dir, fname)
        img = cv2.imread(path)
        if img is None:
            continue

        h, w = img.shape[:2]
        binary = preprocess_for_template(img)

        cv2.imwrite(os.path.join(OUTPUT_DIR, f"crop_{fname}"), img)
        cv2.imwrite(os.path.join(OUTPUT_DIR, f"crop_binary_{fname}"), binary)

        print(f"  {fname}: {w}x{h} -> binary saved")

    print(f"\n{'=' * 60}")
    print(f"  All images saved to: {OUTPUT_DIR}")
    print(f"  Compare template binaries with crop binaries!")
    print(f"{'=' * 60}\n")

if __name__ == "__main__":
    main()
