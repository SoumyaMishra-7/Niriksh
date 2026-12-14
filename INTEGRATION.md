# Niriksh · Integrated pilot

Run `python run_store.py --setup` from the project root with Python 3.12 and Node 24. Repeat after upgrades. Afterwards `python run_store.py` starts Operations on http://127.0.0.1:8000/operations. The original dashboard remains illustrative. The setup installs the local inference dependencies. Native app development and model training use their own environments.

## 1. Shelf vision

Open Shelf lab, choose a local photo or browser-readable video, drag over one shelf row and select Analyze shelf. The browser sends JPEG crops to the configured server for in-memory inference. Use a local server and exclude customers from the crop. The lab never writes to inventory. Reports are local JSON downloads of detections, scores and visible-count changes. Video sampling covers up to one minute at two frames per second. A change requires three consistent samples. Removals and returns are visible count changes and do not identify who moved an item.

Generic mode uses contour regions. Fixed slots compare equal-width product positions with selected labels. Plain cells are candidate gaps. Experimental YOLO locates photo tiles. Check [training and results](edge/models/README.md) before using either classifier. The streaming edge worker separately suppresses unstable readings, checks for camera shift and flags declining detection confidence. Automatic row discovery and reliable physical quantity estimation behind front products remain open.

## 2. Shopper analytics

Activate the virtual environment. From edge/ use `python -m niriksh_edge.main --config configs/shopper_demo.yaml --source entrance.mp4 --realtime`. No weights are required for the built-in upright pedestrian detector. For overhead views provide a tested person model with --model. Calibrate entry line and zone polygons in pixels. Visits and transitions use short-lived track matches. The dashboard displays engagement after 15 seconds, completed dwell percentiles and a camera heatmap. It cannot identify a person across cameras.

## 3. Checkout

Use the same command with configs/queue_demo.yaml and a checkout recording. Place the service line across the exit of the queue. A one-minute warmup precedes extrapolation. Check active longest wait, served wait P90, unconfirmed exits and additional counter estimates. The estimate assumes new counters can match observed service throughput. Counts reset on worker restart.

## 4. Staff app

The Expo React Native client in mobile/ uses individual keys. From that directory run `npm ci`, then `npm start` for device development or `npm run check` for Android JS export. This is not a signed APK. Configure HTTPS on a trusted network. Enter the HTTPS origin, store ID and personal key. Assign a task to the exact configured name. The client stores the session and action queue in SecureStore. While open it polls every five seconds and schedules local alerts. It retries pending actions and checks assignment versions. When the app is closed, server push is not configured. Review pending actions before signing out.

## 5. POS and ERP

Initialize live settings and history using [STORE.md](STORE.md) through the day preceding the first integrated close. In Video & cameras open POS & ERP. For automated integrations send JSON with the integration key or manager key as a Bearer token. Do not send customer data.

- POST /ops/pos/receipts accepts batches of 1–1000 such as `[{"reference":"branch-R1","day":"2026-12-10","units":{"Tea":3}}]`. References must be unique per store across days. The server stores a hash, day and SKU quantities. Matching retries are idempotent. Conflicting retries reject the batch.
- POST /ops/erp/close accepts `{"day":"2026-12-10","stock":{"Tea":{"on_hand":19,"inbound":4}},"traffic":[20,31,23]}`. Include every SKU and use the next closed IST date. This closes sales, reconciles movements and retrains demand. Differences can include restocks, damage and returns. Investigate before acting.
- GET /ops/erp/orders returns proposed quantities for review. No external orders are placed. Vendor-specific transport and field mapping must be configured separately.

## 6. Multi-store access

The default store ID is store-hyd. For a network server configure NIRIKSH_MANAGER_TOKEN for the chain manager, NIRIKSH_EDGE_TOKEN and NIRIKSH_INTEGRATION_TOKEN for the default site and NIRIKSH_STAFF_KEYS as a JSON object mapping staff names to unique personal keys. Leave the legacy shared staff key unset. Configure additional sites using NIRIKSH_SITES with the following shape. Replace every placeholder with a different strong random secret outside the repository.

```json
{"east":{"members":{"Asha":"PERSONAL_SECRET"},"edge":"CAMERA_SECRET","integration":"POS_SECRET"}}
```

Use lowercase letters, digits and hyphens for store IDs. Set store_id in each camera configuration. API clients send X-Niriksh-Store with the store ID. Managers switch branches in Operations and can use GET /ops/network/overview. Each additional site uses a separate SQLite file under NIRIKSH_SITE_DIR (default site-data). Run one server process. The network view covers stores on this server. Independent servers are not automatically replicated.

## 7. Privacy and recovery

Without keys the launcher is for loopback use only. Set keys before exposing any reverse proxy and terminate TLS at the proxy. Use OS access controls and encrypted storage for databases. The edge outbox allows aggregate fields, retries in order and retains rejected payloads locally for inspection. Use `python -m tools.replay_buffer` from edge/ with the same credentials for stopped workers. Separate working directories by site. Camera workers continue measuring during disconnection. The dashboard and local decisions require a reachable server. No cloud backup or automatic cross-server failover is included.

## 8. QCS8550 handoff

Use a separate target environment with the board vendor's compatible QAIRT libraries, ONNX Runtime with QNNExecutionProvider and edge dependencies. Do not install a CPU-only runtime over the target build. Set NIRIKSH_QNN_HTP to the absolute HTP backend library path. From edge/ run

```sh
python -m tools.benchmark models/tiles.onnx /path/to/test.jpg --runtime cpu
python -m tools.benchmark models/tiles-qdq.onnx /path/to/test.jpg --runtime qnn
python -m niriksh_edge.main --config configs/shelf_demo.yaml --source 0 --model models/tiles-qdq.onnx --runtime qnn
```

CPU fallback is disabled for QNN requests. Unsupported graphs or providers must fail. Validate operator support, accuracy, thermal limits, power and concurrent throughput on the actual board before claiming deployment. QDQ conversion and CPU replay alone do not prove QNN compatibility.
