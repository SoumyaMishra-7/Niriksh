# Niriksh · Local operations

Use the **Operations** screen for working data. The original marketing dashboard and app.main API remain a separate seeded showcase. This server serves the compiled React app and runs a single store in SQLite. No camera, model, cloud account or API key is needed for practice.

## Run locally

Use Python 3.12 and Node 24 with npm. First run needs internet to install dependencies and build the UI. From the repository root run

```sh
python run_store.py --setup
```

Open http://127.0.0.1:8000/operations and select **Start scenario**. The next time, run `python run_store.py`. Repeat setup after frontend or dependency changes. Stop with Ctrl+C.

1. Practice starts with a low shelf and a rising queue. Enter a staff name and assign the shelf task.
2. Accept and mark complete. A fresh reading is required. Click **Low stock & rush** to see a false completion reopen.
3. Accept again, mark complete, then **Refill & clear queue**. Check verified tasks and the 24-hour and 7-day counts. Repeat for checkout. Starting again clears only practice history.
4. Choose **Video & cameras**. In a second terminal at the repository root run `python run_store.py --sample`. This creates a nine-second synthetic video and sends actual OpenCV observations of eight, one, then eight rectangles. This tests the pipeline, not retail accuracy. This video uses the same shelf ID and device workspace as the default shelf worker. Run in a test database before adding real sources.

## Device handoff

Activate the project virtual environment with `.store-env\Scripts\Activate.ps1` on Windows PowerShell or `source .store-env/bin/activate` on Linux. From edge/ run one process per camera. Use a unique camera ID per worker and one source per shelf or zone. Edit YAML coordinates in pixels for each input resolution, including shelf coverage at full, entry direction, queue polygon and the service line at the queue exit.

```sh
python -m niriksh_edge.main --config configs/shelf_demo.yaml --source sample.avi --realtime
python -m niriksh_edge.main --config configs/shopper_demo.yaml --source entrance.mp4 --model models/yolo11n.pt --realtime
python -m niriksh_edge.main --config configs/queue_demo.yaml --source checkout.mp4 --model models/yolo11n.pt --realtime
```

Replace a filename with a webcam index or a local RTSP source. Keep credentials out of Git. Use --realtime for files so the backend sees elapsed playback time. The server uses device UTC timestamps. Synchronize clocks. Use a separate test database for replays by setting NIRIKSH_DATABASE_URL before launch. File replays are observations, not practice events.

For people detection install `python -m pip install ultralytics` in the environment and supply trusted local COCO weights with person at class 0. Check THIRD_PARTY_NOTICES.md in edge before distribution. Shelf contours estimate visible area only. To enable placement checks, label all target SKU classes including possible incorrect products, split by recording session, and provide a YOLO data YAML pointing to train/val images, corresponding labels and class names. Run from edge/

```sh
python tools/train_shelf.py --data dataset/data.yaml --weights models/yolo11n.pt
python -m niriksh_edge.main --config configs/shelf_demo.yaml --source 0 --model models/retail.pt
```

Add expected_class with the exact label inside the shelf configuration before placement checks. Keep one SKU per region. Hidden stock cannot be counted from visible area. Training data, retail weights and target hardware benchmarks are not included.

## Local delivery and access

The default launcher listens on loopback with unrestricted local controls. For a private LAN pilot configure three distinct random secrets in the server environment (NIRIKSH_MANAGER_TOKEN, NIRIKSH_STAFF_TOKEN, NIRIKSH_EDGE_TOKEN). Set the edge key only on workers and supply the corresponding manager or staff key in the browser. Run `python -m uvicorn app.store:app --host 127.0.0.1` from backend/ behind a trusted HTTPS reverse proxy and open /operations on the phone. Set NIRIKSH_BACKEND_URL on separate workers. Do not expose the local server publicly. Staff share a role and assignments are labels, not individual identity checks. Foreground updates poll every two seconds. There is no background push service or remote cloud replica.

Disconnect the API while capturing, restart it and inspect outbox-CAMERA.db in edge/. A running worker retries automatically. For stopped workers run `python -m tools.replay_buffer` from edge/. Invalid 422 observations go into the rejected table. Old readings cannot override newer state. Readings over 30 seconds late cannot open or verify jobs. The store retains roughly 30 observations per source plus task history. Keep the server running on one process.

## Interpreting results

Shelf ETA uses a short trend with at least 30 seconds of history, not a trained demand model. Checkout forecasts project the previous minute of arrivals minus service crossings five minutes forward. Allow a minute to warm up. Line placement, occlusion and temporary IoU track loss can affect counts. Footfall resets with its worker. Heatmaps cover the camera frame. Compare against manual counts before operational use. A successful task check confirms a measured condition, not who caused it.

Run `python -m pytest -q` separately inside backend/ and edge/ and `npm run build` at the root. Qualcomm QCS8550 is a future target. The default pipeline runs locally on CPU. QAIRT/QNN execution and any sensor driver remain unvalidated.
