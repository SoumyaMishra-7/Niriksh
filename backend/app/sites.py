"""Per-site SQLite engines. Only server configuration can select database paths."""

import json
import os
import re
from contextvars import ContextVar
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.session import SessionLocal

current = ContextVar("site", default="store-hyd")
DEFAULT = "store-hyd"


def config():
    return json.loads(os.getenv("NIRIKSH_SITES", "{}"))


def ids():
    return [DEFAULT, *[s for s in config() if s != DEFAULT]]


@lru_cache(maxsize=50)
def extra(site, folder):
    from pathlib import Path

    from app import planning, store

    if not re.fullmatch("[a-z0-9-]{1,40}", site):
        raise ValueError("Invalid configured site")
    directory = Path(folder)
    directory.mkdir(exist_ok=True, parents=True)
    engine = create_engine(
        "sqlite:///" + str(directory / (site + ".db")),
        connect_args={"check_same_thread": False},
    )
    for base in [store.Base, planning.Base]:
        base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def sessions(site=None):
    name = site or current.get()
    return (
        SessionLocal
        if name == DEFAULT
        else extra(name, os.getenv("NIRIKSH_SITE_DIR", "site-data"))
    )


def staff():
    if current.get() == DEFAULT:
        return json.loads(os.getenv("NIRIKSH_STAFF_KEYS", "{}"))
    return config()[current.get()].get("members", {})


def credentials():
    result = {"manager": os.getenv("NIRIKSH_MANAGER_TOKEN")}
    for name in ["staff", "edge", "integration"]:
        result[name] = (
            os.getenv("NIRIKSH_" + name.upper() + "_TOKEN")
            if current.get() == DEFAULT
            else config()[current.get()].get(name)
        )
    return result
