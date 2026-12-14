from collections import deque

import cv2
import numpy as np


class Stability:
    """Keep a small anonymous signal history and reject transient readings."""

    def __init__(self):
        self.recent = deque(maxlen=3)
        self.scores = deque(maxlen=120)
        self.previous_count = None
        self.anchor = None

    def check(self, frame, value, obstructed):
        gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (160, 90)).astype(
            np.float32
        )
        if self.anchor is None:
            self.anchor = gray
        shift, quality = cv2.phaseCorrelate(self.anchor, gray)
        moved = quality > 0.25 and (abs(shift[0]) > 14 or abs(shift[1]) > 9)
        if obstructed or moved:
            self.recent.clear()
            return "camera_shift" if moved else "obstructed"
        self.scores.append(value["confidence"])
        value["drift"] = (
            len(self.scores) >= 60
            and np.mean(list(self.scores)[:30]) - np.mean(list(self.scores)[-30:]) > 0.2
        )
        value["drift"] = bool(value["drift"])
        self.recent.append(
            (value["visible_items"], value["misplaced"], value["availability_percent"])
        )
        if (
            len(self.recent) < 3
            or len({v[:2] for v in self.recent}) > 1
            or np.ptp([v[2] for v in self.recent]) > 8
        ):
            return "pending"
        return "stable"
