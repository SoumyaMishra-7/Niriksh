"""POS receipt and ERP inventory adapter for a single store database."""

import json
from datetime import date
from hashlib import sha256

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import JSON, Column, String, select

from app.db.session import engine
from app.decision import Actual, Batch, Count, Label, Settings, Strict
from app.planning import Base, Portfolio, import_batch, report, store_today


class Receipt(Base):
    __tablename__ = "pos_receipts"
    reference = Column(String, primary_key=True)
    day = Column(String, index=True)
    units = Column(JSON)


class CloseRecord(Base):
    __tablename__ = "erp_closes"
    day = Column(String, primary_key=True)
    digest = Column(String)


Base.metadata.create_all(engine)


class Sale(Strict):
    reference: Label
    day: date
    units: dict[Label, Count] = Field(min_length=1, max_length=30)


class Inventory(Strict):
    on_hand: Count
    inbound: Count = 0


class Close(Strict):
    day: date
    stock: dict[Label, Inventory]
    traffic: tuple[Count, Count, Count]


def portfolio(db):
    p = db.get(Portfolio, "live")
    if not p:
        raise HTTPException(409, "Load sales history and SKU settings first")
    return p


def record(db, sale):
    key = sha256(sale.reference.encode()).hexdigest()
    day = sale.day.isoformat()
    previous = db.get(Receipt, key)
    if previous:
        if previous.day != day or previous.units != sale.units:
            raise HTTPException(409, "Conflicting receipt reference")
        return {"duplicate": True}
    p = portfolio(db)
    if day in p.history or sale.day > store_today():
        raise HTTPException(409, "Date closed or in the future")
    if not set(sale.units) <= {v["sku"] for v in p.settings["products"]}:
        raise HTTPException(422, "Unknown SKU")
    db.add(Receipt(reference=key, day=day, units=sale.units))
    db.flush()
    return {"duplicate": False}


def close(db, payload):
    day = payload.day.isoformat()
    digest = sha256(
        json.dumps(payload.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()
    prior = db.get(CloseRecord, day)
    if prior:
        if prior.digest != digest:
            raise HTTPException(409, "Conflicting ERP close")
        return {"duplicate": True}
    p = portfolio(db)
    config = Settings.model_validate(p.settings)
    if day in p.history or day < max(p.history):
        raise HTTPException(409, "Already closed")
    sales = {item.sku: 0 for item in config.products}
    if set(sales) != set(payload.stock):
        raise HTTPException(422, "Supply a stock snapshot for every SKU")
    for receipt in db.scalars(select(Receipt).where(Receipt.day == day)):
        for sku, qty in receipt.units.items():
            sales[sku] += qty
    discrepancies = {}
    for item in config.products:
        stock = payload.stock[item.sku]
        delta = stock.on_hand - (item.on_hand - sales[item.sku])
        if delta:
            discrepancies[item.sku] = delta
        item.on_hand = stock.on_hand
        item.inbound = stock.inbound
    if max(sales.values()) > 1000000:
        raise HTTPException(422, "Daily volume exceeds supported range")
    import_batch(
        db,
        "live",
        Batch(
            settings=config,
            days=[Actual(day=payload.day, sales=sales, traffic=payload.traffic)],
        ),
    )
    db.add(CloseRecord(day=day, digest=digest))
    return {
        "duplicate": False,
        "sales": sales,
        "unreconciled_movements": discrepancies,
        "revision": report(db, "live")["revision"],
    }
