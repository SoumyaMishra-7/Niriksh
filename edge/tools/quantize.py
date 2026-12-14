"""Static QDQ calibration for compatible QNN targets. Run offline on a development machine."""

import argparse
from pathlib import Path

import cv2
from niriksh_edge.detectors.onnx import ONNXDetector
from onnxruntime.quantization import (
    CalibrationDataReader,
    QuantFormat,
    QuantType,
    quantize_static,
)

p = argparse.ArgumentParser()
p.add_argument("model")
p.add_argument("calibration", type=Path)
p.add_argument("output", type=Path)
args = p.parse_args()
if args.output.exists():
    p.error("Choose a new file")
detector = ONNXDetector(args.model)
name = detector.engine.session.get_inputs()[0].name
paths = sorted(
    path
    for path in args.calibration.iterdir()
    if path.suffix.lower() in (".jpg", ".png", ".jpeg")
)
if len(paths) < 1:
    p.error("Supply representative images")


class Samples(CalibrationDataReader):
    def __init__(self):
        self.rewind()

    def rewind(self):
        self.iterator = iter(paths)

    def get_next(self):
        path = next(self.iterator, None)
        if path is None:
            return None
        return {name: detector.prepare(cv2.imread(str(path)))[0]}


import onnx

# Keep box coordinates and class scores on separate scales.
last = onnx.load(args.model).graph.node[-1]
quantize_static(
    args.model,
    str(args.output),
    Samples(),
    nodes_to_exclude=[last.name] if last.op_type == "Concat" else [],
    quant_format=QuantFormat.QDQ,
    activation_type=QuantType.QUInt8,
    weight_type=QuantType.QUInt8,
)
