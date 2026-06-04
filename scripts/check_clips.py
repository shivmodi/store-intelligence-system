"""Quick helper: prints resolution, fps, and duration of every clip in a folder.
Run this to know the exact pixel dimensions before setting zone bboxes.

Usage:
    python scripts/check_clips.py data/clips/store2
"""
import os, sys

def check(folder):
    try:
        import cv2
    except ImportError:
        print("pip install opencv-python-headless")
        sys.exit(1)

    clips = [f for f in sorted(os.listdir(folder))
             if f.lower().endswith((".mp4", ".avi", ".mov"))]
    if not clips:
        print(f"No video files found in {folder}")
        return

    print(f"\n{'File':<30} {'W':>6} {'H':>6} {'FPS':>6} {'Duration':>10}")
    print("-" * 65)
    for name in clips:
        path = os.path.join(folder, name)
        cap = cv2.VideoCapture(path)
        w   = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h   = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        dur = frames / fps if fps else 0
        cap.release()
        print(f"{name:<30} {w:>6} {h:>6} {fps:>6.1f} {dur:>9.0f}s")
    print()
    print("Use width/height above as the coordinate space for zone bboxes in store_layout.json")

if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else "data/clips"
    check(folder)
