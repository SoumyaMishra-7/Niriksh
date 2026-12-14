"""Run from edge with python -m tools.benchmark MODEL IMAGE."""

from argparse import ArgumentParser
from time import perf_counter

import cv2
import numpy as np
from niriksh_edge.detectors.onnx import ONNXDetector

p = ArgumentParser()
p.add_argument("model")
p.add_argument("image")
p.add_argument("--runtime", choices=["cpu", "qnn"], default="cpu")
args = p.parse_args()
d = ONNXDetector(args.model, args.runtime)
image = cv2.imread(args.image)
if image is None:
    p.error("Image not readable")
times = []
for i in range(35):
    start = perf_counter()
    boxes = d.predict(image)
    if i >= 5:
        times.append((perf_counter() - start) * 1000)
print(
    d.engine.session.get_providers(),
    "p50/p95 ms",
    np.percentile(times, [50, 95]),
    "detections",
    len(boxes),
)
