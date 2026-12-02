"""The fictional Banana world: products, channels, vendors and the true effects.

All names here are made up. The generator, the docs and the tests read from this file.
"""

from __future__ import annotations

PRODUCTS = [
    # sku, name, category, list_price, margin_pct, notes
    ("BP-8", "BananaPhone 8", "Phone", 1299, 0.30, "Current flagship"),
    ("BP-8L", "BananaPhone 8 Lite", "Phone", 899, 0.26, "Substitute of BananaPhone 8"),
    ("BP-7", "BananaPhone 7", "Phone", 999, 0.22, "Last year's model"),
    ("BPD-A", "BananaPad Air", "Tablet", 899, 0.30, ""),
    ("BPD-M", "BananaPad Mini", "Tablet", 699, 0.28, "Substitute of BananaPad Air"),
    ("BBK-13", "BananaBook 13", "Laptop", 1599, 0.27, ""),
    ("BBK-15", "BananaBook 15", "Laptop", 2099, 0.29, "Substitute of BananaBook 13"),
    ("BW-5", "BananaWatch 5", "Wearable", 599, 0.33, ""),
    ("BBD-P", "BananaBuds Pro", "Audio", 349, 0.38, ""),
    ("BBD", "BananaBuds", "Audio", 219, 0.35, "Substitute of BananaBuds Pro"),
    ("ACC-PEEL", "Peel Case", "Accessory", 69, 0.55, "Halo from phones"),
    ("ACC-BUNCH", "Bunch Charger", "Accessory", 49, 0.58, "Halo from phones, tablets, laptops"),
    ("ACC-STEM", "Stem Cable", "Accessory", 29, 0.60, "Halo from all devices"),
    ("SVC-CARE", "BananaCare+", "Service", 199, 0.70, "Attach rate from devices"),
]

SKUS = [p[0] for p in PRODUCTS]
PRODUCT = {
    p[0]: dict(zip(["sku", "name", "category", "list_price", "margin", "notes"], p, strict=True))
    for p in PRODUCTS
}
DEVICE_CATEGORIES = ["Phone", "Tablet", "Laptop", "Wearable", "Audio"]
HALO_SKUS = ["ACC-PEEL", "ACC-BUNCH", "ACC-STEM", "SVC-CARE"]
PROMOTABLE_SKUS = [s for s in SKUS if s != "SVC-CARE"]

CHANNELS = [
    ("OM", "OrangeMart", "Online marketplace"),
    ("KM", "KiwiMall", "Online marketplace"),
    ("BSO", "Banana Store Online", "Own channel"),
]
CHANNEL_IDS = [c[0] for c in CHANNELS]
CHANNEL_NAME = {c[0]: c[1] for c in CHANNELS}
MARKETPLACES = ["OM", "KM"]

VENDORS = [
    ("V0", "Banana Direct"),
    ("V1", "Peel & Co"),
    ("V2", "Yellow Tech Retail"),
    ("V3", "Split Digital"),
    ("V4", "Ripe Gadgets"),
]
VENDOR_NAME = dict(VENDORS)

# Which vendor sells each category on each channel. One vendor per SKU x channel.
VENDOR_BY_CATEGORY = {
    "OM": {
        "Phone": "V1",
        "Accessory": "V1",
        "Tablet": "V2",
        "Laptop": "V2",
        "Wearable": "V2",
        "Audio": "V3",
        "Service": "V3",
    },
    "KM": {
        "Phone": "V2",
        "Tablet": "V2",
        "Accessory": "V1",
        "Laptop": "V4",
        "Wearable": "V4",
        "Audio": "V4",
        "Service": "V4",
    },
    "BSO": {
        c: "V0" for c in ["Phone", "Tablet", "Laptop", "Wearable", "Audio", "Accessory", "Service"]
    },
}


def vendor_for(sku: str, channel_id: str) -> str:
    return VENDOR_BY_CATEGORY[channel_id][PRODUCT[sku]["category"]]


VENDOR_CHANNELS = sorted({(v, c) for c, m in VENDOR_BY_CATEGORY.items() for v in m.values()})

# Substitute pairs (symmetric). Strength = share of the substitute effect.
SUBSTITUTES = [
    ("BP-8", "BP-8L", 1.0),
    ("BPD-A", "BPD-M", 1.0),
    ("BBK-13", "BBK-15", 1.0),
    ("BBD-P", "BBD", 1.0),
]


def substitutes_of(sku: str) -> list[str]:
    out = [b for a, b, _ in SUBSTITUTES if a == sku] + [a for a, b, _ in SUBSTITUTES if b == sku]
    return out


# Halo: accessory units per device unit, by device category.
HALO = [
    ("Phone", "ACC-PEEL", 0.30),
    ("Phone", "ACC-BUNCH", 0.15),
    ("Tablet", "ACC-BUNCH", 0.15),
    ("Laptop", "ACC-BUNCH", 0.15),
    ("Phone", "ACC-STEM", 0.10),
    ("Tablet", "ACC-STEM", 0.10),
    ("Laptop", "ACC-STEM", 0.10),
    ("Wearable", "ACC-STEM", 0.10),
    ("Audio", "ACC-STEM", 0.10),
    ("Phone", "SVC-CARE", 0.08),
    ("Tablet", "SVC-CARE", 0.08),
    ("Laptop", "SVC-CARE", 0.08),
    ("Wearable", "SVC-CARE", 0.08),
]


def halo_rates_for_category(category: str) -> dict[str, float]:
    return {acc: r for cat, acc, r in HALO if cat == category}


# True effects used by the generator.
ELASTICITY = {
    "Phone": -1.2,
    "Tablet": -1.5,
    "Laptop": -1.5,
    "Wearable": -2.0,
    "Audio": -2.0,
    "Accessory": -2.5,
    "Service": -1.0,
}
KIWI_ELASTICITY_MULTIPLIER = 1.3
CROSS_CHANNEL_CANNIBALISATION = 0.25
SUBSTITUTE_CANNIBALISATION = 0.15
PULL_FORWARD_RATE = 0.20
PULL_FORWARD_DAYS = 14
NOISE_SIGMA = 0.08

# Units per day on OrangeMart before seasonality. Accessory and service values are
# the stand-alone demand; halo units come on top.
BASE_LEVEL = {
    "BP-8": 60,
    "BP-8L": 55,
    "BP-7": 80,
    "BPD-A": 35,
    "BPD-M": 35,
    "BBK-13": 20,
    "BBK-15": 15,
    "BW-5": 40,
    "BBD-P": 70,
    "BBD": 90,
    "ACC-PEEL": 40,
    "ACC-BUNCH": 40,
    "ACC-STEM": 80,
    "SVC-CARE": 5,
}
CHANNEL_SCALE = {"OM": 1.0, "KM": 0.55, "BSO": 0.4}
RETURN_RATE = {
    "Phone": 0.03,
    "Tablet": 0.03,
    "Laptop": 0.04,
    "Wearable": 0.05,
    "Audio": 0.06,
    "Accessory": 0.04,
    "Service": 0.01,
}

# Pricing policy limits (max discount by category). The generator respects them.
DISCOUNT_LIMIT = {
    "Phone": 0.20,
    "Tablet": 0.20,
    "Laptop": 0.20,
    "Wearable": 0.25,
    "Audio": 0.25,
    "Accessory": 0.25,
    "Service": 0.10,
}

DOW_FACTOR = [0.95, 0.92, 0.95, 1.0, 1.05, 1.15, 1.10]  # Monday first
MONTH_FACTOR = {
    1: 0.95,
    2: 0.90,
    3: 0.95,
    4: 0.95,
    5: 1.0,
    6: 1.05,
    7: 1.0,
    8: 1.0,
    9: 1.05,
    10: 1.05,
    11: 1.15,
    12: 1.2,
}
MEGA_EVENTS = {(9, 9): "9.9", (10, 10): "10.10", (11, 11): "11.11", (12, 12): "12.12"}
EVENT_MULT = {
    "9.9": {"OM": 1.8, "KM": 1.8, "BSO": 1.2},
    "10.10": {"OM": 1.8, "KM": 1.8, "BSO": 1.2},
    "11.11": {"OM": 2.6, "KM": 2.4, "BSO": 1.4},
    "12.12": {"OM": 2.1, "KM": 2.0, "BSO": 1.3},
    "Payday": {"OM": 1.3, "KM": 1.3, "BSO": 1.1},
    "Lunar New Year": {"OM": 0.7, "KM": 0.7, "BSO": 0.7},
    "Phone launch": {"OM": 1.0, "KM": 1.0, "BSO": 1.0},
}
LUNAR_NEW_YEAR = {
    2023: "2023-01-22",
    2024: "2024-02-10",
    2025: "2025-01-29",
    2026: "2026-02-17",
    2027: "2027-02-06",
    2028: "2028-01-26",
    2029: "2029-02-13",
    2030: "2030-02-03",
}
