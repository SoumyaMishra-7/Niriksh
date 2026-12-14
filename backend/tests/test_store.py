from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
from app.store import app, Reading, Job, SessionLocal
import pytest


@pytest.fixture
def store(monkeypatch):
    for role in ["EDGE", "MANAGER", "STAFF"]:
        monkeypatch.delenv("NIRIKSH_" + role + "_TOKEN", raising=False)
    with SessionLocal.begin() as db:
        db.query(Reading).delete()
        db.query(Job).delete()
    return TestClient(app)


def test_closed_loop(store):
    base = "/ops/practice"
    assert store.post(base + "/run/start").is_success
    assert not store.get("/ops/live").json()["readings"]
    data = store.get(base).json()
    assert len(data["jobs"]) == 2
    assert next(x for x in data["readings"] if x["kind"] == "shelf")["eta"] == 1.7
    for j in data["jobs"]:
        url = base + "/jobs/" + j["id"]
        assert store.post(url, json={"action": "complete"}).status_code == 409
        for step in ("assign", "accept", "complete"):
            assert store.post(url, json={"action": step, "owner": "Ria"}).is_success
    store.post(base + "/run/low")
    for j in store.get(base).json()["jobs"]:
        assert j["status"] == "reopened"
        for step in ("accept", "complete"):
            assert store.post(
                base + "/jobs/" + j["id"], json={"action": step}
            ).is_success
    store.post(base + "/run/restore")
    assert store.get(base).json()["reports"][0]["verified"] == 2


def test_live_order_and_privacy(store):
    now = datetime.now(timezone.utc)
    body = dict(
        event_id="unique-event",
        event_type="shelf.observation",
        timestamp=now.isoformat(),
        payload=dict(
            shelf_id="A",
            availability_percent=87,
            confidence=0.9,
            misplaced=1,
            raw_frame="secret",
        ),
    )
    post = lambda: store.post("/api/v1/edge/events", json=body).json()["accepted"]
    assert post() and not post()
    body.update(
        event_id="older-event", timestamp=(now - timedelta(seconds=60)).isoformat()
    )
    assert not post()
    snapshot = store.get("/ops/live")
    assert "secret" not in snapshot.text
    assert len(snapshot.json()["jobs"]) == 1


def test_permissions(store, monkeypatch):
    monkeypatch.setenv("NIRIKSH_STAFF_TOKEN", "staff")
    assert store.get("/ops/live").status_code == 401
    assert (
        store.post(
            "/ops/practice/run/start", headers={"Authorization": "Bearer staff"}
        ).status_code
        == 403
    )
