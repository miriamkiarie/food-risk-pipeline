"""SIMULATED market price reports. Every event carries source='SIMULATED' and must never be
mixed into real results or shown as real."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

import numpy as np


def simulate_price_reports(markets: list[str], commodities: list[str], n: int, seed: int = 20261217,
                           start: datetime | None = None, base_price: float = 100.0,
                           bad_share: float = 0.0) -> list[dict]:
    """bad_share is the share of deliberately broken events, to prove the validator catches them."""
    rng = np.random.default_rng(seed)
    t0 = start or datetime(2026, 12, 1, tzinfo=UTC)
    events = []
    for i in range(n):
        m = str(rng.choice(markets))
        c = str(rng.choice(commodities))
        ts = t0 + timedelta(minutes=int(i * 7))
        price = round(float(base_price * rng.lognormal(0, 0.15)), 2)
        if rng.random() < bad_share:
            price = float(rng.choice([-5.0, 0.0, 1e7]))
        eid = hashlib.sha256(f"{seed}|{i}|{m}|{c}|{ts.isoformat()}".encode()).hexdigest()[:16]
        events.append({"event_id": eid, "market": m, "commodity": c, "price_kes": price,
                       "reported_at": ts.isoformat(), "source": "SIMULATED"})
    return events
