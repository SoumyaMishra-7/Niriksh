from datetime import UTC, datetime

import cv2
import numpy as np
import pytest
from app.commerce import CloseRecord, Receipt
from app.decision import DAY, example
from app.planning import Monitor, Portfolio, store_today
from app.store import Job, Reading, SessionLocal, app
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch, tmp_path):
    for key in [
        "STAFF_TOKEN",
        "MANAGER_TOKEN",
        "INTEGRATION_TOKEN",
        "EDGE_TOKEN",
        "SITES",
        "STAFF_KEYS",
    ]:
        monkeypatch.delenv("NIRIKSH_" + key, raising=False)
    monkeypatch.setenv("NIRIKSH_SITE_DIR", str(tmp_path))
    with SessionLocal.begin() as db:
        for model in (Receipt, CloseRecord, Portfolio, Monitor, Job, Reading):
            db.query(model).delete()
    return TestClient(app)


def test_images(client):
    photo = np.full((200, 300, 3), 100, np.uint8)
    cv2.rectangle(photo, (10, 20), (96, 159), (20, 140, 240), -1)
    raw = cv2.imencode(".jpg", photo)[1].tobytes()
    assert client.post("/ops/vision/frame?slots=2", content=raw).json()["empty"] == [2]
    assert client.post("/ops/vision/frame?slots=-1", content=raw).is_success
    assert client.post("/ops/vision/frame", content=b"fake").status_code == 422


def test_commerce(client):
    d = store_today() - DAY
    batch = example(d)
    batch.days = batch.days[-30:]
    assert client.post("/ops/live/plan", json=batch.model_dump(mode="json")).is_success
    body = dict(reference="receipt-1", day=d.isoformat(), units={"Tea": 3})
    url = "/ops/pos/receipts"
    assert client.post(url, json=[body, body]).json() == {
        "inserted": 1,
        "duplicates": 1,
    }
    assert client.post(url, json=[dict(body, units={"Tea": 2})]).status_code == 409
    close = dict(
        day=d.isoformat(),
        traffic=[12, 15, 20],
        stock={"Tea": {"on_hand": 19}, "Rice": {"on_hand": 110}},
    )
    response = client.post("/ops/erp/close", json=close).json()
    assert response["revision"] == 2 and response["unreconciled_movements"] == {}
    assert client.post("/ops/erp/close", json=close).json()["duplicate"]
    assert len(client.get("/ops/erp/orders").json()["lines"]) == 2


def test_scope(client, monkeypatch):
    monkeypatch.setenv("NIRIKSH_MANAGER_TOKEN", "boss")
    monkeypatch.setenv(
        "NIRIKSH_SITES", '{"east":{"members":{"Asha":"a","Bob":"b"},"edge":"device"}}'
    )

    def auth(key, site="east"):
        return {"X-Niriksh-Store": site, "Authorization": "Bearer " + key}

    assert client.get("/ops/live", headers=auth("a", "store-hyd")).status_code == 401
    assert client.get("/ops/network/overview", headers=auth("a")).status_code == 403
    payload = dict(
        event_type="shelf.observation",
        event_id="scope-event",
        timestamp=datetime.now(UTC).isoformat(),
        payload=dict(shelf_id="A3", confidence=0.9, availability_percent=5),
    )
    assert client.post(
        "/api/v1/edge/events", headers=auth("device"), json=payload
    ).is_success
    assert not client.get("/ops/live", headers=auth("boss", "store-hyd")).json()["jobs"]
    job = client.get("/ops/live", headers=auth("boss")).json()["jobs"][0]
    path = "/ops/live/jobs/" + job["id"]
    assert client.post(
        path, headers=auth("boss"), json={"action": "assign", "owner": "Asha"}
    ).is_success
    assert not client.get("/ops/live", headers=auth("b")).json()["jobs"]
    assert (
        client.post(path, headers=auth("b"), json={"action": "accept"}).status_code
        == 403
    )
    assert (
        client.post(
            path, headers=auth("a"), json={"action": "accept", "expected": 0}
        ).status_code
        == 409
    )
    assert client.post(path, headers=auth("a"), json={"action": "accept"}).is_success
    assert (
        client.get("/ops/network/overview", headers=auth("boss")).json()[1]["open"] == 1
    )
