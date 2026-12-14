"""Local demand learning and constrained planning. All dates are store business days."""

from collections import Counter
from datetime import date, timedelta
from math import ceil, cos, pi, sin
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

Count = Annotated[int, Field(ge=0, le=1000000, strict=True)]
Label = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^\S.*$")]
Shift = Literal["Morning", "Afternoon", "Evening"]
SHIFTS = ("Morning", "Afternoon", "Evening")
DAY = timedelta(days=1)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Product(Strict):
    sku: Label
    shelf: Label
    on_hand: Count
    inbound: Count = 0
    margin: float = Field(gt=0, le=100000)
    lead_days: int = Field(ge=1, le=6)
    capacity: Count
    pack: int = Field(default=1, ge=1, le=10000)
    service_level: float = Field(default=0.9, ge=0.5, le=0.99)


class Worker(Strict):
    name: Label
    shifts: list[Shift] = Field(min_length=1, max_length=3)
    unavailable: set[date] = Field(default_factory=set)
    max_days: int = Field(default=5, ge=1, le=7)


class Settings(Strict):
    products: list[Product] = Field(min_length=1, max_length=30)
    workers: list[Worker] = Field(max_length=40)
    festivals: dict[date, Label] = Field(default_factory=dict, max_length=1000)
    customers_per_worker: int = Field(default=30, ge=1, le=1000)
    basket_margin: float = Field(default=50, gt=0, le=100000)

    @model_validator(mode="after")
    def unique(self):
        for values in (
            [p.sku for p in self.products],
            [p.shelf for p in self.products],
            [w.name for w in self.workers],
        ):
            if len(set(values)) != len(values):
                raise ValueError("SKU, shelf and worker names must be unique")
        return self


class Actual(Strict):
    day: date
    sales: dict[Label, Count]
    traffic: tuple[Count, Count, Count]


class Batch(Strict):
    settings: Settings | None = None
    days: list[Actual] = Field(default_factory=list, max_length=1825)
    revision: int | None = Field(default=None, ge=0)


def design(days, calendar):
    """Explicit features permit additive contributions and a festival counterfactual."""
    start = days[0]
    labels = (
        ["base", "trend"]
        + ["weekday"] * 6
        + ["annual season"] * 2
        + ["festival", "festival eve"]
    )
    rows = []
    for d in days:
        phase = 2 * pi * d.timetuple().tm_yday / 365.25
        rows.append(
            [
                1,
                (d - start).days / 365,
                *[int(d.weekday() == k) for k in range(1, 7)],
                sin(phase),
                cos(phase),
                int(d in calendar),
                int(d + DAY in calendar),
            ]
        )
    return np.asarray(rows, dtype=float), labels


def fit(x, y):
    penalty = np.eye(x.shape[1]) * 1.5
    penalty[0, 0] = 0
    return np.linalg.solve(x.T @ x + penalty, x.T @ y)


def scores(actual, pred):
    errors = np.abs(np.asarray(actual) - np.asarray(pred))
    total = sum(actual)
    return {
        "n": len(actual),
        "mae": round(float(errors.mean()), 2) if len(errors) else None,
        "wape": round(float(errors.sum() * 100 / total), 1) if total else None,
    }


def forecast(days, series, calendar):
    # Train only before the evaluation block, then refit on all closed days.
    forward = [days[-1] + DAY * i for i in range(1, 8)]
    x, labels = design(days + forward, calendar)
    seen = sum(k in calendar for k in days)
    y = np.asarray(series, dtype=float)
    n = len(y)
    hold = min(28, n // 4)
    cut = n - hold
    out = {}
    for col in range(y.shape[1]):
        target = y[:, col]
        pred = np.maximum(0, x[cut:n] @ fit(x[:cut], target[:cut]))
        naive = np.resize(target[cut - 7 : cut], hold)
        test = scores(target[cut:], pred)
        baseline = scores(target[cut:], naive)
        use_ml = test["mae"] <= baseline["mae"]
        errors = target[cut:] - (pred if use_ml else naive)
        coef = fit(x[:n], target)
        future = np.maximum(0, x[n:] @ coef) if use_ml else target[-7:]
        test_result = test if use_ml else baseline
        scale = max(1, float(np.mean(target[cut:])))
        # This is a reliability index, not a probability.
        reliability = 100 * min(1, n / 90) / (1 + test_result["mae"] / scale)
        rows = []
        for i, d in enumerate(forward):
            parts = Counter()
            for name, value in zip(labels, x[n + i] * coef):
                parts[name] += round(float(value), 2)
            if not use_ml:
                parts = {"same weekday last week": float(future[i])}
            special = calendar.get(d)
            event_factor = min(1, (seen + 1) / 5) if special else 1
            rows.append(
                {
                    "day": d.isoformat(),
                    "units": round(float(future[i]), 1),
                    "festival": special,
                    "confidence": round(reliability * event_factor),
                    "drivers": dict(parts),
                }
            )
        out[col] = {
            "method": "Ridge regression" if use_ml else "Weekly baseline",
            "days": rows,
            "mae": test_result["mae"],
            "wape": test_result["wape"],
            "holdout": hold,
            "ridge_mae": test["mae"],
            "baseline_mae": baseline["mae"],
            "errors": errors.tolist(),
            "weights": coef.tolist(),
        }
    return out


def inventory(product, model):
    horizon = product.lead_days + 1
    demand = sum(r["units"] for r in model["days"][:horizon])
    residuals = np.convolve(model["errors"], np.ones(horizon), mode="valid")
    scenarios = np.maximum(0, demand + residuals)
    quantile = float(
        np.quantile(scenarios, product.service_level, method="inverted_cdf")
    )
    stock = product.on_hand + product.inbound
    target = ceil(quantile)
    # Convex asymmetric loss. Its discrete minimum is at a pack adjacent to the quantile or a bound.
    maxpacks = max(0, product.capacity - stock) // product.pack
    lower = int(max(0, quantile - stock) // product.pack)

    def cost(packs):
        delta = scenarios - stock - packs * product.pack
        return float(
            np.mean(
                np.maximum(delta, 0) * product.service_level
                + np.maximum(-delta, 0) * (1 - product.service_level)
            )
        )

    candidates = {0, maxpacks, min(lower, maxpacks), min(lower + 1, maxpacks)}
    order = min(candidates, key=lambda k: (cost(k), k)) * product.pack
    remaining = product.on_hand
    empty = None
    for i, r in enumerate(model["days"]):
        if i == product.lead_days:
            remaining += product.inbound
        remaining -= r["units"]
        if remaining <= 0:
            empty = r["day"]
            break
    shortage = max(0, target - stock)
    return dict(
        sku=product.sku,
        shelf=product.shelf,
        order=order,
        target=target,
        shortfall=max(0, shortage - order),
        empty=empty,
        impact=round(shortage * product.margin, 2),
        rationale=f"{demand:.1f} forecast units over {horizon} days. Target {target} at {product.service_level:.0%} service level. "
        f"{product.on_hand} on hand, {product.inbound} inbound. Pack {product.pack}, capacity {product.capacity}.",
        **{k: v for k, v in model.items() if k not in ("errors", "weights")},
    )


def schedule(workers, traffic, capacity):
    """Daily bipartite matching, prioritising peak load and rotating available staff."""
    counts = Counter()
    last_late = set()
    roster = []
    for i in range(7):
        day = date.fromisoformat(traffic[0]["days"][i]["day"])
        volume = [m["days"][i]["units"] for m in traffic]
        need = [ceil(v / capacity) for v in volume]
        eligible = {
            s: sorted(
                (
                    w.name
                    for w in workers
                    if s in w.shifts
                    and day not in w.unavailable
                    and counts[w.name] < w.max_days
                    and not (s == "Morning" and w.name in last_late)
                ),
                key=lambda name: (counts[name], name),
            )
            for s in SHIFTS
        }
        matched = {}

        def place(shift, visited, eligible=eligible, matched=matched):
            for name in eligible[shift]:
                if name in visited:
                    continue
                visited.add(name)
                if name not in matched or place(matched[name], visited):
                    matched[name] = shift
                    return True
            return False

        slots = sorted(
            (
                (volume[j] / (k + 1), s)
                for j, s in enumerate(SHIFTS)
                for k in range(min(need[j], len(workers)))
            ),
            reverse=True,
        )
        for _, s in slots:
            place(s, set())
        counts.update(matched.keys())
        last_late = {name for name, s in matched.items() if s == "Evening"}
        for j, s in enumerate(SHIFTS):
            names = [name for name, shift in matched.items() if shift == s]
            roster.append(
                {
                    "day": day.isoformat(),
                    "shift": s,
                    "customers": volume[j],
                    "needed": need[j],
                    "staff": names,
                    "gap": need[j] - len(names),
                    "confidence": traffic[j]["days"][i]["confidence"],
                }
            )
    return roster


def plan(settings, history):
    days = [h.day for h in history]
    series = [
        [h.sales[p.sku] for p in settings.products] + list(h.traffic) for h in history
    ]
    models = forecast(days, series, settings.festivals)
    products = [inventory(p, models[i]) for i, p in enumerate(settings.products)]
    traffic = [models[len(products) + j] for j in range(3)]
    return {
        "products": sorted(products, key=lambda p: -p["impact"]),
        "roster": schedule(settings.workers, traffic, settings.customers_per_worker),
        "coefficients": [m["weights"] for m in models.values()],
        "traffic_metrics": [
            {k: m[k] for k in ("method", "mae", "wape")} for m in traffic
        ],
    }


def example(today):
    holidays = {
        today + DAY * i: "Sample festival"
        for i in (-490, -365, -270, -185, -120, -60, -20, 3)
    }
    settings = Settings(
        products=[
            Product(
                sku="Tea",
                shelf="A3",
                on_hand=22,
                margin=18,
                lead_days=2,
                capacity=180,
                pack=6,
            ),
            Product(
                sku="Rice",
                shelf="B2",
                on_hand=110,
                margin=24,
                lead_days=3,
                capacity=240,
                pack=10,
            ),
        ],
        workers=[
            Worker(name=name, shifts=list(SHIFTS))
            for name in ["Asha", "Kabir", "Riya", "Dev", "Tara", "Neel", "Sara", "Arun"]
        ],
        festivals=holidays,
    )
    days = []
    rng = np.random.default_rng(71)
    for i in range(540):
        d = today - DAY * (540 - i)
        peak = (
            1
            + 0.4 * (d.weekday() >= 5)
            + 0.65 * (d in holidays)
            + 0.25 * (d + DAY in holidays)
        )
        season = sin(d.timetuple().tm_yday * 2 * pi / 365.25)
        days.append(
            Actual(
                day=d,
                sales={
                    "Tea": max(0, round(21 * peak + 5 * season + rng.normal(0, 2))),
                    "Rice": max(0, round(15 * peak - 3 * season + rng.normal(0, 2))),
                },
                traffic=tuple(round(k * peak + rng.normal(0, 3)) for k in (23, 38, 52)),
            )
        )
    return Batch(settings=settings, days=days)
