"""Single-store local server. No simulator seed, reset endpoint or remote dependencies."""

import os
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import JSON, Column, Float, String, delete, select
from sqlalchemy.orm import DeclarativeBase

from app import planning
from app.db.session import SessionLocal, engine
from app.decision import Batch, example
from app.schemas.domain import EdgeEvent, QueueObservation, ShelfObservation


class Base(DeclarativeBase):
    pass


app = FastAPI(title="Niriksh local store")
lock = Lock()
dist = Path(__file__).resolve().parents[2] / "dist"


class Reading(Base):
    __tablename__ = "store_readings"
    id = Column(String, primary_key=True)
    mode = Column(String, index=True)
    source = Column(String, index=True)
    at = Column(Float, index=True)
    data = Column(JSON)


class Job(Base):
    __tablename__ = "store_jobs"
    id = Column(String, primary_key=True)
    mode = Column(String)
    source = Column(String)
    title = Column(String)
    owner = Column(String, default="")
    status = Column(String, default="open")
    created = Column(Float)
    changed = Column(Float)


for table in (Reading.__table__, Job.__table__):
    table.create(engine, checkfirst=True)


class Shelf(ShelfObservation):
    misplaced: int = Field(default=0, ge=0)
    visible_items: int = Field(default=0, ge=0)


class Queue(QueueObservation):
    average_wait_seconds: float = Field(default=0, ge=0)


class Zone(BaseModel):
    zone_id: str
    occupancy: int = Field(ge=0)
    average_dwell_seconds: float = Field(ge=0)
    grid: list[list[float]] = Field(default_factory=list, max_length=12)


class Traffic(BaseModel):
    entries: int = Field(ge=0)
    exits: int = Field(ge=0)


class Health(BaseModel):
    status: str = Field(pattern="^(offline|online|low_light|obstructed|frozen)$")


models = {
    "shelf.observation": (Shelf, "shelf_id"),
    "queue.observation": (Queue, "queue_id"),
    "zone.occupancy": (Zone, "zone_id"),
    "footfall.observation": (Traffic, None),
    "camera.health": (Health, None),
}


def role(token):
    keys = {
        name: os.getenv("NIRIKSH_" + name.upper() + "_TOKEN")
        for name in ("manager", "staff", "edge")
    }
    if not any(keys.values()):
        return "local"
    for name, key in keys.items():
        if key and secrets.compare_digest(token or "", "Bearer " + key):
            return name
    raise HTTPException(401, "Enter your store access key")


def require(token, *allowed):
    value = role(token)
    if value != "local" and value not in allowed:
        raise HTTPException(403, "Insufficient permissions")
    return value


def check_mode(mode):
    if mode not in ("practice", "live"):
        raise HTTPException(404, "Unknown workspace")


def add(db, mode, event):
    if db.get(Reading, event.event_id):
        return False
    kind = event.event_type.split(".")[0]
    model, key = models[event.event_type]
    try:
        value = model.model_validate(event.payload)
    except ValidationError as exc:
        raise HTTPException(422, "Invalid observation") from exc
    data = value.model_dump()
    if isinstance(value, Zone) and any(len(row) > 16 for row in value.grid):
        raise HTTPException(422, "Heatmap too large")
    source = kind + "/" + (data[key] if key else event.camera_id or "unknown")
    at = event.timestamp.timestamp()
    if at > time.time() + 30:
        raise HTTPException(422, "Check device clock")
    history = db.scalars(
        select(Reading)
        .where(Reading.mode == mode, Reading.source == source)
        .order_by(Reading.at.desc())
        .limit(30)
    ).all()
    if len(history) == 30:
        db.execute(
            delete(Reading).where(
                Reading.mode == mode,
                Reading.source == source,
                Reading.at < history[-1].at,
            )
        )
    if history and at <= history[0].at:
        return False
    data.update(camera=event.camera_id, kind=kind)
    issue = None
    clear = False
    if kind == "shelf":
        level = value.availability_percent
        rates = []
        for prev in history:
            old = prev.data["availability_percent"]
            if old + 3 < level or at - prev.at > 1800:
                break
            if at - prev.at >= 10:
                rates.append((old - level) * 60 / (at - prev.at))
        rate = max(0, rates[-1]) if rates else 0
        eta = round(level / rate, 1) if rate else None
        data.update(rate=round(rate, 2), eta=eta)
        if value.confidence < 0.45:
            data["uncertain"] = True
        elif value.misplaced:
            issue = "Correct product placement"
        elif level <= 25 or (eta is not None and eta <= 15):
            issue = "Replenish shelf"
        else:
            clear = level >= 50
    elif kind == "queue":
        forecast = max(
            0,
            round(value.current_length + 5 * (value.arrival_rate - value.service_rate)),
        )
        data["forecast"] = forecast
        if max(forecast, value.current_length) >= 6:
            issue = "Open another counter"
        clear = max(forecast, value.current_length) <= 4
    elif kind == "camera":
        clear = value.status == "online"
        if not clear:
            issue = "Check camera"
    if kind in ("queue", "shelf"):
        coverage = min(1, len(history) / 15)
        if kind == "shelf":
            coverage *= value.confidence if rates else 0
        data["reliability"] = round(100 * coverage)
    planning.measure(db, mode, source, at, data)
    db.add(Reading(id=event.event_id, mode=mode, source=source, at=at, data=data))
    now = time.time()
    job = db.scalar(
        select(Job).where(
            Job.mode == mode, Job.source == source, Job.status != "verified"
        )
    )
    if mode == "live" and now - at > 30:
        db.flush()
        return True
    if (
        job
        and job.status == "checking"
        and at > job.changed
        and not data.get("uncertain")
    ):
        job.status = "verified" if clear else "reopened"
        job.changed = now
    elif issue and not job:
        db.add(
            Job(
                id=uuid4().hex,
                mode=mode,
                source=source,
                title=issue,
                created=now,
                changed=now,
            )
        )
    db.flush()
    return True


@app.post("/api/v1/edge/events")
def ingest(event: EdgeEvent, authorization: str | None = Header(None)):
    require(authorization, "edge")
    with lock, SessionLocal.begin() as db:
        accepted = add(db, "live", event)
    return {"accepted": accepted, "duplicate_or_old": not accepted}


@app.get("/ops/{mode}")
def snapshot(mode: str, authorization: str | None = Header(None)):
    user = require(authorization, "manager", "staff")
    check_mode(mode)
    with SessionLocal() as db:
        from sqlalchemy import func

        latest = (
            select(Reading.source, func.max(Reading.at).label("at"))
            .where(Reading.mode == mode)
            .group_by(Reading.source)
            .subquery()
        )
        rows = db.scalars(
            select(Reading)
            .join(
                latest,
                (Reading.source == latest.c.source) & (Reading.at == latest.c.at),
            )
            .where(Reading.mode == mode)
            .order_by(Reading.source)
        ).all()
        jobs = db.scalars(
            select(Job).where(Job.mode == mode).order_by(Job.created.desc())
        ).all()
        return {
            "role": user,
            "readings": [dict(source=r.source, at=r.at, **r.data) for r in rows],
            "jobs": planning.prioritize(db, mode, jobs, rows),
            "reports": [
                {
                    "days": n,
                    "raised": sum(j.created >= time.time() - 86400 * n for j in jobs),
                    "verified": sum(
                        j.status == "verified" and j.changed >= time.time() - 86400 * n
                        for j in jobs
                    ),
                }
                for n in (1, 7)
            ],
        }


class Change(BaseModel):
    action: str
    owner: str = Field(default="", max_length=60)


@app.post("/ops/{mode}/jobs/{job_id}")
def update(
    mode: str, job_id: str, change: Change, authorization: str | None = Header(None)
):
    check_mode(mode)
    require(authorization, "manager") if change.action == "assign" else require(
        authorization, "staff", "manager"
    )
    with lock, SessionLocal.begin() as db:
        job = db.get(Job, job_id)
        if not job or job.mode != mode:
            raise HTTPException(404, "Task unavailable")
        if (
            change.action == "assign"
            and job.status in ("open", "assigned", "reopened")
            and change.owner.strip()
        ):
            job.owner = change.owner.strip()
            job.status = "assigned"
        elif change.action == "accept" and job.status in ("assigned", "reopened"):
            job.status = "working"
        elif change.action == "complete" and job.status == "working":
            job.status = "checking"
        else:
            raise HTTPException(409, "Refresh the task or check the assignee")
        job.changed = time.time()
        return {"status": job.status}


@app.post("/ops/practice/run/{step}")
def scenario(step: str, authorization: str | None = Header(None)):
    require(authorization, "manager")
    with lock, SessionLocal.begin() as db:
        now = time.time()

        def emit(kind, payload, age=0):
            add(
                db,
                "practice",
                EdgeEvent(
                    event_id=uuid4().hex,
                    event_type=kind,
                    camera_id="Practice",
                    timestamp=datetime.fromtimestamp(now - age, UTC),
                    payload=payload,
                ),
            )

        if step == "start":
            for table in (Job, Reading, planning.Monitor):
                db.execute(delete(table).where(table.mode == "practice"))
            emit(
                "shelf.observation",
                {"shelf_id": "A3", "availability_percent": 80, "confidence": 0.92},
                300,
            )
            emit("footfall.observation", {"entries": 23, "exits": 17})
            emit(
                "zone.occupancy",
                {
                    "zone_id": "Grocery",
                    "occupancy": 6,
                    "average_dwell_seconds": 43,
                    "grid": [
                        [0, 1, 2, 3, 0, 0, 0, 0],
                        [0, 3, 8, 9, 4, 0, 0, 0],
                        [0, 2, 5, 8, 7, 4, 0, 0],
                        [0, 0, 1, 4, 6, 2, 0, 0],
                    ],
                },
            )
        elif step not in ("low", "restore", "misplace"):
            raise HTTPException(404)
        ok = step == "restore"
        emit(
            "shelf.observation",
            {
                "shelf_id": "A3",
                "availability_percent": 90 if ok else 20,
                "misplaced": int(step == "misplace"),
                "confidence": 0.95,
                "visible_items": 9 if ok else 2,
            },
        )
        emit(
            "queue.observation",
            {
                "queue_id": "Counter 2",
                "current_length": 2 if ok else 5,
                "arrival_rate": 1 if ok else 3,
                "service_rate": 2,
                "average_wait_seconds": 35 if ok else 112,
            },
        )
    return {"ok": True}


@app.get("/ops/{mode}/plan")
def read_plan(mode: str, authorization: str | None = Header(None)):
    require(authorization, "manager")
    check_mode(mode)
    with SessionLocal() as db:
        return planning.report(db, mode)


@app.post("/ops/{mode}/plan")
def learn(mode: str, batch: Batch, authorization: str | None = Header(None)):
    require(authorization, "manager")
    check_mode(mode)
    with lock, SessionLocal.begin() as db:
        planning.import_batch(db, mode, batch)
        return planning.report(db, mode)


@app.post("/ops/practice/sample")
def train_sample(authorization: str | None = Header(None)):
    require(authorization, "manager")
    with lock, SessionLocal.begin() as db:
        if not db.get(planning.Portfolio, "practice"):
            planning.import_batch(db, "practice", example(planning.store_today()))
        return planning.report(db, "practice")


if dist.is_dir():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/")
    def redirect():
        from fastapi.responses import RedirectResponse

        return RedirectResponse("/operations")

    @app.get("/operations")
    def home():
        return FileResponse(dist / "index.html")
