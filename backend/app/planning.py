"""Persist closed days, versioned forecasts and outcome measurements locally."""

import time
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import JSON, Column, Float, String, select
from sqlalchemy.orm import DeclarativeBase

from app.db.session import engine
from app.decision import DAY, Actual, Settings, plan, scores


class Base(DeclarativeBase):
    pass


class Portfolio(Base):
    __tablename__ = "decision_models"
    mode = Column(String, primary_key=True)
    settings = Column(JSON)
    history = Column(JSON)
    result = Column(JSON)
    pending = Column(JSON)
    outcomes = Column(JSON)
    versions = Column(JSON)


class Monitor(Base):
    __tablename__ = "decision_monitor"
    mode = Column(String, primary_key=True)
    source = Column(String, primary_key=True)
    next_at = Column(Float)
    target = Column(Float)
    errors = Column(JSON)


Base.metadata.create_all(engine)


def store_today():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def import_batch(db, mode, batch):
    state = db.get(Portfolio, mode)
    current = state.versions[-1]["revision"] if state else 0
    if batch.revision is not None and batch.revision != current:
        raise HTTPException(409, "Plan changed. Reload before saving.")
    settings = batch.settings or (
        Settings.model_validate(state.settings) if state else None
    )
    if settings is None:
        raise HTTPException(422, "Configure products and staff first")
    sku = {p.sku for p in settings.products}
    existing = state.history if state else {}
    if state and sku != set(next(iter(existing.values()))["sales"]):
        raise HTTPException(422, "Keep the same SKU list for this history")
    history = dict(existing)
    seen = set()
    for actual in batch.days:
        day = actual.day.isoformat()
        if day in seen or set(actual.sales) != sku:
            raise HTTPException(
                422, "Send each date once and include every configured SKU"
            )
        seen.add(day)
        if mode == "live" and actual.day >= store_today():
            raise HTTPException(
                422, "Live history accepts closed business days only (IST)"
            )
        if day in existing and existing[day] != actual.model_dump(mode="json"):
            raise HTTPException(409, "Closed sales cannot be overwritten")
        history[day] = actual.model_dump(mode="json")
    config = settings.model_dump(mode="json")
    if state and history == existing and config == state.settings:
        return
    dates = sorted(history)
    if len(dates) < 28:
        raise HTTPException(422, "At least 28 consecutive closed days are required")
    if (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days != len(
        dates
    ) - 1:
        raise HTTPException(
            422, "Fill missing business dates, including zero-sales days"
        )
    version = current + 1
    pending = dict(state.pending) if state else {}
    outcomes = list(state.outcomes) if state else []
    for day in sorted(set(pending) & set(history)):
        old = pending.pop(day)
        row = history[day]
        for name, value in old["sales"].items():
            outcomes.append(
                {
                    "day": day,
                    "revision": old["revision"],
                    "series": "sales",
                    "name": name,
                    "forecast": value,
                    "actual": row["sales"][name],
                }
            )
        for j, value in enumerate(old["traffic"]):
            outcomes.append(
                {
                    "day": day,
                    "revision": old["revision"],
                    "series": "traffic",
                    "name": str(j),
                    "forecast": value,
                    "actual": row["traffic"][j],
                }
            )
    data = [Actual.model_validate(history[d]) for d in dates[-1095:]]
    result = plan(settings, data)
    for i in range(7):
        day = result["products"][0]["days"][i]["day"]
        # Preserve the first issued forecast, even on a later retraining.
        if mode == "practice" or date.fromisoformat(day) >= store_today():
            pending.setdefault(
                day,
                {
                    "revision": version,
                    "sales": {
                        p["sku"]: p["days"][i]["units"] for p in result["products"]
                    },
                    "traffic": [
                        r["customers"] for r in result["roster"] if r["day"] == day
                    ],
                },
            )
    record = {
        "revision": version,
        "trained_at": time.time(),
        "through": dates[-1],
        "samples": len(data),
        "models": {p["sku"]: p["method"] for p in result["products"]},
    }
    if not state:
        state = Portfolio(mode=mode)
        db.add(state)
    state.settings = config
    state.history = history
    state.result = result
    state.pending = pending
    state.outcomes = outcomes[-10000:]
    state.versions = ((state.versions or []) + [record])[-50:]
    db.flush()


def report(db, mode):
    state = db.get(Portfolio, mode)
    measurements = [
        {
            "source": m.source,
            "n": len(m.errors),
            "mae": round(sum(m.errors) / len(m.errors), 2) if m.errors else None,
        }
        for m in db.scalars(select(Monitor).where(Monitor.mode == mode))
    ]
    if not state:
        return {"monitor": measurements, "revision": 0}
    actuals = {}
    for series in ("sales", "traffic"):
        matches = [o for o in state.outcomes if o["series"] == series]
        actuals[series] = scores(
            [m["actual"] for m in matches], [m["forecast"] for m in matches]
        )
    latest = state.versions[-1]
    return dict(
        **latest,
        settings=state.settings,
        products=state.result["products"],
        roster=state.result["roster"],
        stale=mode == "live"
        and date.fromisoformat(latest["through"]) < store_today() - DAY,
        monitor=measurements,
        actuals=actuals,
        versions=state.versions[-5:],
        outcomes=state.outcomes[-20:],
    )


def measure(db, mode, source, at, data):
    if data.get("uncertain") or data["kind"] not in ("queue", "shelf"):
        return
    queue = data["kind"] == "queue"
    actual = data["current_length"] if queue else data["availability_percent"]
    forecast = data["forecast"] if queue else max(0, actual - 5 * data["rate"])
    row = db.get(Monitor, (mode, source))
    if row and at < row.next_at:
        return
    if row is None:
        row = Monitor(mode=mode, source=source, errors=[])
        db.add(row)
    elif at - row.next_at <= 30:
        row.errors = (row.errors + [abs(actual - row.target)])[-200:]
    row.next_at = at + 300
    row.target = forecast


def prioritize(db, mode, jobs, readings):
    state = db.get(Portfolio, mode)
    config = state.settings if state else {}
    if (
        state
        and mode == "live"
        and date.fromisoformat(state.versions[-1]["through"]) < store_today() - DAY
    ):
        config = {}
    products = {"shelf/" + p["shelf"]: p for p in config.get("products", [])}
    latest = {r.source: r.data for r in readings}
    ranked = []
    for job in jobs:
        item = {c.name: getattr(job, c.name) for c in job.__table__.columns}
        d = latest.get(job.source, {})
        impact = 0
        note = "Inspect device to restore visibility"
        if d.get("kind") == "queue":
            count = max(0, max(d["forecast"], d["current_length"]) - 4)
            margin = config.get("basket_margin", 50)
            impact = count * margin
            note = f"{count} shoppers over target × ₹{margin:g} basket margin" + (
                " (assumed)" if not config else ""
            )
        elif d.get("kind") == "shelf":
            p = products.get(job.source)
            if p:
                pred = next(v for v in state.result["products"] if v["sku"] == p["sku"])
                demand = pred["days"][0]["units"]
                risk = 1 - d["availability_percent"] / 100
                if d.get("misplaced") or (d.get("eta") is not None and d["eta"] <= 15):
                    risk = 1
                impact = p["margin"] * demand * risk
                note = f"{demand:g} forecast units × ₹{p['margin']:g} margin × {risk:.0%} shelf exposure"
            else:
                note = "Configure a shelf margin to estimate exposure"
        item.update(
            impact=round(impact, 2),
            reason=note,
            priority="High" if impact >= 250 else "Medium" if impact > 0 else "Review",
        )
        ranked.append(item)
    return sorted(ranked, key=lambda j: (-j["impact"], j["created"]))
