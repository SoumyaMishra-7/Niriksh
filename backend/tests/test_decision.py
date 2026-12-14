from collections import Counter
from datetime import date

import pytest
from app.db.session import SessionLocal
from app.decision import DAY, Product, example, forecast, inventory, plan
from app.planning import Monitor, Portfolio, measure, store_today
from app.store import Job, Reading, app
from fastapi.testclient import TestClient


@pytest.fixture
def api(monkeypatch):
    for role in ("STAFF", "MANAGER", "EDGE"):
        monkeypatch.delenv("NIRIKSH_" + role + "_TOKEN", raising=False)
    with SessionLocal.begin() as db:
        for table in (Monitor, Portfolio, Job, Reading):
            db.query(table).delete()
    return TestClient(app)


def test_calendar_and_reliability():
    batch = example(date(2026, 12, 14))
    result = plan(batch.settings, batch.days)
    item = next(p for p in result["products"] if p["sku"] == "Tea")
    assert item["mae"] < item["baseline_mae"]
    assert item["days"][3]["drivers"]["festival"] > 5
    assert item["days"][0]["drivers"]["annual season"] != 0
    for row in item["days"]:
        assert 0 <= row["confidence"] <= 100
        assert abs(sum(row["drivers"].values()) - row["units"]) < 0.15


def test_baseline_and_zeros():
    days = [date(2025, 1, 1) + DAY * i for i in range(56)]
    result = forecast(days, [[i % 7, 0] for i in range(56)], {})
    assert result[0]["method"] == "Weekly baseline"
    assert result[0]["mae"] == 0
    assert result[1]["wape"] is None


def test_capacity_and_pack():
    p = Product(
        sku="tea", shelf="A", on_hand=4, capacity=17, lead_days=2, margin=20, pack=6
    )
    forecast_data = {
        "days": [{"day": str(i), "units": 10} for i in range(7)],
        "errors": [0] * 7,
    }
    result = inventory(p, forecast_data)
    assert (
        result["order"] == 12 and result["shortfall"] == 14 and result["empty"] == "0"
    )
    p.on_hand = 100
    assert inventory(p, forecast_data)["order"] == 0


def test_staff_limits_and_availability():
    start = date(2026, 12, 14)
    batch = example(start)
    batch.settings.workers = batch.settings.workers[:3]
    batch.settings.workers[0].unavailable = {start}
    batch.settings.workers[1].shifts = ["Evening"]
    rows = plan(batch.settings, batch.days)["roster"]
    assert len(rows) == 21 and sum(r["gap"] for r in rows) > 0
    seen = Counter()
    for i in range(0, 21, 3):
        names = [n for row in rows[i : i + 3] for n in row["staff"]]
        assert len(names) == len(set(names))
        if i:
            assert not set(rows[i]["staff"]) & set(rows[i - 1]["staff"])
        else:
            assert "Asha" not in names
        assert "Kabir" not in rows[i]["staff"] + rows[i + 1]["staff"]
        seen.update(names)
    assert max(seen.values()) <= 5


def test_score_original_forecast_and_retrain(api):
    p = api.post("/ops/practice/sample").json()
    assert p["revision"] == 1 and api.get("/ops/live/plan").json()["revision"] == 0
    row = p["products"][0]["days"][0]
    payload = {
        "days": [
            {
                "day": row["day"],
                "sales": {"Tea": 18, "Rice": 9},
                "traffic": [12, 20, 24],
            }
        ]
    }
    url = "/ops/practice/plan"
    p2 = api.post(url, json=payload).json()
    assert p2["revision"] == 2 and p2["actuals"]["sales"]["n"] == 2
    assert p2["actuals"]["traffic"]["n"] == 3
    assert (
        next(o for o in p2["outcomes"] if o["name"] == p["products"][0]["sku"])[
            "forecast"
        ]
        == row["units"]
    )
    assert api.post(url, json=payload).json()["revision"] == 2
    assert api.post(url, json={"revision": 1}).status_code == 409
    payload["days"][0]["sales"]["Tea"] = 221
    assert api.post(url, json=payload).status_code == 409
    assert api.get(url).json()["revision"] == 2


def test_live_validation_and_permissions(api, monkeypatch):
    b = example(store_today())
    b.days = b.days[-29:]
    url = "/ops/live/plan"
    payload = b.model_dump(mode="json")
    assert api.post(url, json=payload).status_code == 200
    bad = payload["days"][-1]
    bad["day"] = store_today().isoformat()
    assert api.post(url, json={"days": [bad]}).status_code == 422
    monkeypatch.setenv("NIRIKSH_STAFF_TOKEN", "abc")
    assert api.get(url, headers={"Authorization": "Bearer abc"}).status_code == 403


def test_gaps_and_missing_products(api):
    b = example(store_today()).model_dump(mode="json")
    del b["days"][100]
    assert api.post("/ops/live/plan", json=b).status_code == 422
    del b["days"][0]["sales"]["Tea"]
    assert api.post("/ops/live/plan", json=b).status_code == 422
    assert api.get("/ops/live/plan").json()["revision"] == 0


def test_business_priority(api):
    p = api.post("/ops/practice/sample").json()
    api.post("/ops/practice/run/start")
    config = p["settings"]
    for margin, source in [(1, "queue/Counter 2"), (200, "shelf/A3")]:
        config["products"][0]["margin"] = margin
        assert api.post("/ops/practice/plan", json={"settings": config}).is_success
        assert api.get("/ops/practice").json()["jobs"][0]["source"] == source


def test_monitor_horizon(api):
    with SessionLocal.begin() as db:
        data = {"kind": "queue", "current_length": 2, "forecast": 7}
        for t in [1, 200, 301, 760]:
            measure(db, "live", "queue/Q", t, data)
            db.flush()
    assert api.get("/ops/live/plan").json()["monitor"] == [
        {"source": "queue/Q", "mae": 5, "n": 1}
    ]
