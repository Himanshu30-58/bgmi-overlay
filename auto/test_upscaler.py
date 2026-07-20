"""Quick test to verify Real-ESRGAN upscaler is working."""
import sys, os, cv2, numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from stats_scanner import ImageUpscaler

# Load your image as a cv2 numpy array (which is what Real-ESRGAN needs)
test_img = cv2.imread(r"C:\Users\himan\Downloads\download.png")
if test_img is None:
    print("[ERROR] Could not load image!")
    sys.exit(1)

print(f"[1] Loaded image: {test_img.shape[1]}x{test_img.shape[0]}")

print("[2] Initializing Real-ESRGAN...")
upscaler = ImageUpscaler()
print(f"[3] Method: {upscaler.method}")

print("[4] Upscaling...")
result = upscaler.upscale(test_img)
print(f"[5] Result: {result.shape[1]}x{result.shape[0]}")

print(f"[OK] Real-ESRGAN is working! {test_img.shape[1]}x{test_img.shape[0]} -> {result.shape[1]}x{result.shape[0]}")

# Save upscaled for visual comparison
os.makedirs(os.path.join(os.path.dirname(__file__), "debug"), exist_ok=True)
cv2.imwrite(os.path.join(os.path.dirname(__file__), "debug", "test_upscaled.png"), result)
print("[6] Saved to auto/debug/test_upscaled.png")
