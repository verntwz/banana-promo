"""Find Banana entities (products, channels, vendors, events, promos) named in a question."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from data import world as W

EVENT_NAMES = ["9.9", "10.10", "11.11", "12.12", "Payday", "Lunar New Year", "Phone launch"]
CATEGORIES = ["Phone", "Tablet", "Laptop", "Wearable", "Audio", "Accessory", "Service"]


@dataclass
class Entities:
    products: list[str] = field(default_factory=list)  # SKUs
    channels: list[str] = field(default_factory=list)
    vendors: list[str] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    promos: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    years: list[int] = field(default_factory=list)

    def any(self) -> bool:
        return any(
            [self.products, self.channels, self.vendors, self.events, self.promos, self.categories]
        )

    def node_ids(self) -> list[str]:
        return (
            [f"product:{s}" for s in self.products]
            + [f"channel:{c}" for c in self.channels]
            + [f"vendor:{v}" for v in self.vendors]
            + [f"event:{e}" for e in self.events]
            + [f"promo:{p}" for p in self.promos]
            + [f"category:{c}" for c in self.categories]
        )


@lru_cache(maxsize=1)
def _patterns():
    prods = sorted(((p[1], p[0]) for p in W.PRODUCTS), key=lambda x: -len(x[0]))
    chans = [(name, cid) for cid, name, _ in W.CHANNELS]
    vends = [(name, vid) for vid, name in W.VENDORS]
    return prods, chans, vends


def find(text: str) -> Entities:
    t = text.lower()
    e = Entities()
    prods, chans, vends = _patterns()
    masked = t
    for name, sku in prods:
        n = name.lower()
        if re.search(rf"\b{re.escape(n)}\b", masked):
            e.products.append(sku)
            masked = re.sub(rf"\b{re.escape(n)}\b", " ", masked)
    for sku in W.SKUS:
        if re.search(rf"(?<![\w-]){re.escape(sku.lower())}(?![\w-])", t) and sku not in e.products:
            e.products.append(sku)
    for name, cid in chans:
        if name.lower() in t:
            e.channels.append(cid)
    for name, vid in vends:
        if name.lower() in t:
            e.vendors.append(vid)
    for ev in EVENT_NAMES:
        if re.search(rf"(?<![\d.]){re.escape(ev.lower())}(?![\d])", t):
            e.events.append(ev)
    e.promos = [p.upper() for p in re.findall(r"\bp\d{3}\b", t)]
    for c in CATEGORIES:
        if re.search(rf"\b{c.lower()}s?\b", t) or (c == "Accessory" and "accessories" in t):
            e.categories.append(c)
    e.years = [int(y) for y in re.findall(r"\b(20\d\d)\b", t)]
    return e
