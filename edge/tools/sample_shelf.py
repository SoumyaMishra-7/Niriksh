"""Create a synthetic fixture with full, near-empty and replenished shelf views."""

import cv2
import numpy as np

if __name__ == "__main__":
    video = cv2.VideoWriter(
        "sample.avi", cv2.VideoWriter_fourcc(*"MJPG"), 5, (640, 480)
    )
    if not video.isOpened():
        raise RuntimeError("MJPG encoding unavailable")
    for count in (8, 1, 8):
        frame = np.full((480, 640, 3), 115, dtype=np.uint8)
        for i in range(count):
            x, y = 90 + 120 * (i % 4), 70 + 175 * (i // 4)
            cv2.rectangle(frame, (x, y), (x + 96, y + 150), (245, 240, 235), -1)
        for _ in range(15):
            video.write(frame)
    video.release()
