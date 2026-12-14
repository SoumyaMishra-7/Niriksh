"""An allowlist at the outbox boundary prevents frame or tracker retention."""

FIELDS = {
    "shelf.observation": "shelf_id availability_percent visible_items misplaced confidence movement drift",
    "queue.observation": "queue_id current_length service_rate arrival_rate average_wait_seconds p50_wait_seconds p90_wait_seconds confidence window_seconds unconfirmed_exits longest_wait_seconds",
    "zone.occupancy": "zone_id occupancy visits engaged p90_dwell transitions average_dwell_seconds grid window_seconds",
    "footfall.observation": "entries exits window_seconds",
    "camera.health": "status confidence",
}


def sanitize(event):
    body = event.as_dict()
    data = body["payload"]
    selected = {}
    for k in FIELDS[body["event_type"]].split():
        if k not in data:
            continue
        v = data[k]
        if k == "grid":
            v = [[float(x) for x in row[:16]] for row in v[:12]]
        elif k == "transitions":
            v = {str(name)[:64]: int(count) for name, count in list(v.items())[:64]}
        elif k.endswith("_id") or k == "status":
            v = str(v)[:80]
        elif not isinstance(v, (int, float, bool)):
            raise ValueError("Expected numeric measurement")
        selected[k] = v
    body["payload"] = selected
    body["store_id"] = event.store_id
    return body
