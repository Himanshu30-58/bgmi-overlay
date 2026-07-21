"""Check width of white regions to distinguish '1' (thin) from '0' (wide)."""
import os, cv2, numpy as np

CROP_DIR = os.path.join(os.path.dirname(__file__), "debug", "full_pipeline")

for slot in range(9):
    for ki in range(4):
        path = os.path.join(CROP_DIR, f"step6_slot{slot}_kill{ki}.png")
        if not os.path.exists(path):
            continue
        img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        _, binary = cv2.threshold(img, 100, 255, cv2.THRESH_BINARY)
        white_ratio = np.sum(binary > 0) / binary.size
        
        # Find bounding box width of white pixels
        coords = np.where(binary > 0)
        if len(coords[0]) > 0:
            min_y, max_y = coords[0].min(), coords[0].max()
            min_x, max_x = coords[1].min(), coords[1].max()
            bbox_w = max_x - min_x + 1
            bbox_h = max_y - min_y + 1
        else:
            bbox_w, bbox_h = 0, 0
        
        print(f"  Slot {slot} Kill {ki}: ratio={white_ratio*100:5.2f}%  bbox={bbox_w}x{bbox_h}")
    print()
