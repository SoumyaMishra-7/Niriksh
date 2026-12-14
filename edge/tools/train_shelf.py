"""Train and validate with local, licensed weights and a labelled YOLO dataset."""

import argparse
from pathlib import Path
import shutil


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--weights", type=Path, required=True)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--epochs", type=int, default=40)
    p.add_argument("--output", type=Path, default=Path("models/retail.pt"))
    args = p.parse_args()
    if not args.weights.is_file() or not args.data.is_file() or args.epochs < 1:
        p.error("Supply existing weights, dataset YAML and positive epochs")
    if args.output.exists():
        p.error("Choose a new output file to preserve previous weights")
    from ultralytics import YOLO

    model = YOLO(str(args.weights))
    model.train(
        data=str(args.data.resolve()),
        epochs=args.epochs,
        imgsz=640,
        project="runs",
        name="retail",
    )
    best = Path(model.trainer.best)
    metrics = YOLO(str(best)).val(data=str(args.data.resolve()), split="val")
    print("Validation mAP50-95", metrics.box.map)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(best, args.output)


if __name__ == "__main__":
    main()
