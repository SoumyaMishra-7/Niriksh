# Experimental shelf models

These models use six packaged-product classes from Marcus Klasson et al., [GroceryStoreDataset](https://github.com/marcusklasson/GroceryStoreDataset/tree/fc80ba90f803d79d0383df52c5a4ac5de99ff6fc). The dataset license is in ../retail/LICENSE-dataset.txt. No source photos or customer recordings are bundled.

- ../retail/catalog.json is a ridge classifier on spatial HSV histograms. Training used 178 natural photos. The predefined test split gave 112 correct top-1 labels out of 170 single-product photos. For equal-width slots use a tightly aligned, face-on row. Scores are uncalibrated. An unknown item can match a known label.
- tiles.onnx is a YOLO11n model trained from scratch using Ultralytics 8.4.238 for 24 CPU epochs at 192 pixels. The generator samples 96 training, 24 validation and 24 test composites from the corresponding, separate photo splits. Boxes enclose pasted photo tiles. The test split produced mAP50 0.5886 and mAP50–95 0.4687 using the Ultralytics evaluator. These results do not estimate natural shelf performance.
- tiles-qdq.onnx is a QDQ conversion calibrated with the training composites. At score 0.20, class-agnostic NMS 0.45 and matching IoU 0.50, CPU inference correctly matched 35 of 71 tiles for float and 33 of 71 for QDQ. Neither file is qualified for on-device use. Review the Ultralytics AGPL-3.0 terms before distribution. See ../THIRD_PARTY_NOTICES.md.

The labels are Tropicana Apple, Arla Medium, Arla Standard, Oatly Milk, Alpro Blueberry and Alpro Vanilla. To reproduce, use the dataset directory containing train.txt with a separate training environment including torch, torchvision, Ultralytics, OpenCV, ONNX and ONNX Runtime. Run from edge/

```sh
python retail/catalog.py /path/to/GroceryStoreDataset/dataset
python retail/train_tiles.py /path/to/GroceryStoreDataset/dataset /tmp/tiles
python -m tools.quantize models/tiles.onnx /tmp/tiles/images/train /tmp/candidate.onnx
```

The catalog command rewrites the local JSON. The training command places its candidate under the destination runs directory. For a real deployment use separately annotated aisle video and the training instructions in STORE.md. Reserve different store visits for validation and testing.
