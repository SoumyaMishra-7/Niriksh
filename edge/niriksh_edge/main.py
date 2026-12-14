import argparse
import asyncio
import logging
import os
import threading

from niriksh_edge.config import CameraConfig
from niriksh_edge.detectors import ContourProductDetector, YoloDetector
from niriksh_edge.detectors.classical import PedestrianDetector
from niriksh_edge.events import NirikshEventClient
from niriksh_edge.runtime.pipeline import EdgePipeline


def main():
    p = argparse.ArgumentParser(description="Niriksh local-only edge vision pipeline")
    p.add_argument("--config", default="configs/shelf_demo.yaml")
    p.add_argument("--source")
    p.add_argument("--model")
    p.add_argument("--runtime", choices=["auto", "cpu", "qnn"], default="auto")
    p.add_argument("--visualize", action="store_true")
    p.add_argument("--realtime", action="store_true")
    args = p.parse_args()
    logging.basicConfig(
        level=os.getenv("NIRIKSH_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    config = CameraConfig.load(args.config)
    if args.source:
        config.source = int(args.source) if args.source.isdigit() else args.source
    if config.raw.get("shelf", {}).get("expected_class") and not args.model:
        p.error("Supply trained SKU weights for expected_class")
    if args.model and args.model.endswith(".onnx"):
        from niriksh_edge.detectors.onnx import ONNXDetector

        detector = ONNXDetector(
            args.model,
            args.runtime,
            config.raw.get("detection", {}).get("min_confidence", 0.45),
            config.role != "shelf",
        )
    elif args.runtime != "auto":
        p.error("Explicit CPU/QNN runtime requires an ONNX model")
    else:
        detector = (
            YoloDetector(
                args.model,
                config.raw.get("detection", {}).get("min_confidence", 0.45),
                [0]
                if config.role in ("entrance", "checkout", "general_zone")
                else None,
            )
            if args.model
            else ContourProductDetector()
            if config.role == "shelf"
            else PedestrianDetector()
        )
    client = NirikshEventClient(
        os.getenv("NIRIKSH_BACKEND_URL", "http://localhost:8000"),
        buffer_path=f"outbox-{config.store_id}-{config.camera_id}.db",
        token=os.getenv("NIRIKSH_EDGE_TOKEN"),
    )
    loop = asyncio.new_event_loop()
    worker = threading.Thread(
        target=lambda: (
            asyncio.set_event_loop(loop),
            loop.run_until_complete(client.run()),
        ),
        daemon=True,
    )
    worker.start()
    try:
        EdgePipeline(config, detector, client).run(args.visualize, args.realtime)
    finally:
        client.stop()
        worker.join(10)


if __name__ == "__main__":
    main()
