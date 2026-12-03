"""Write the synthetic documents. Every number in a document comes from the data."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from data import world as W

AGREEMENT_TERMS = {
    "V1": {
        "max_vendor_share": 50,
        "map_discount": 20,
        "stock": 2000,
        "penalty": 5000,
        "match_hours": 48,
        "notice_days": 14,
        "categories": "phones and accessories",
    },
    "V2": {
        "max_vendor_share": 60,
        "map_discount": 18,
        "stock": 1200,
        "penalty": 8000,
        "match_hours": 24,
        "notice_days": 21,
        "categories": "phones, tablets, laptops and wearables",
    },
    "V3": {
        "max_vendor_share": 40,
        "map_discount": 25,
        "stock": 3000,
        "penalty": 3000,
        "match_hours": 72,
        "notice_days": 10,
        "categories": "audio and BananaCare+",
    },
    "V4": {
        "max_vendor_share": 30,
        "map_discount": 22,
        "stock": 1500,
        "penalty": 4000,
        "match_hours": 48,
        "notice_days": 14,
        "categories": "laptops, wearables, audio, accessories and BananaCare+",
    },
}


def front_matter(meta: dict) -> str:
    lines = ["---"]
    for k, v in meta.items():
        lines.append(f"{k}: {'' if v is None else v}")
    lines.append("---")
    return "\n".join(lines)


def money(x: float) -> str:
    return f"SGD {x:,.0f}"


def funding_text(p) -> str:
    return (
        f"Banana {p.banana_share:.0%}, Vendor {p.vendor_share:.0%}, Platform {p.platform_share:.0%}"
    )


def vendor_agreement(vid: str, end: date) -> tuple[str, str]:
    t = AGREEMENT_TERMS[vid]
    name = W.VENDOR_NAME[vid]
    chans = sorted({c for v, c in W.VENDOR_CHANNELS if v == vid})
    chan_names = " and ".join(W.CHANNEL_NAME[c] for c in chans)
    doc_id = f"AGR-{vid}"
    meta = {
        "doc_id": doc_id,
        "doc_type": "vendor_agreement",
        "title": f"Promo agreement: {name}",
        "vendor_id": vid,
        "channel_id": chans[0] if len(chans) == 1 else None,
        "date": str(end - timedelta(days=700)),
        "access_level": "restricted",
    }
    body = f"""# Promo agreement: {name}

This agreement sets the promo rules between Banana and {name}. {name} sells Banana {t["categories"]} on {chan_names}.

## Funding rules

- {name} may fund up to {t["max_vendor_share"]}% of any promo discount.
- Banana funds the rest, unless the platform adds a voucher.
- Each party pays its own share of the fixed cost (ads and placement fees), in line with its share of the discount.
- {name} must confirm its funding share in writing {t["notice_days"]} days before a promo starts.

## Price-matching clause

If {name} lowers a Banana price on one marketplace, it must match the same price on its other Banana listings within {t["match_hours"]} hours. Banana may ask {name} to end a price that it did not approve.

## Minimum advertised price

{name} must not advertise any Banana product below list price minus {t["map_discount"]}%, unless Banana approves a deeper promo in writing. Platform vouchers do not count toward this limit.

## Stock commitment

For each mega sale (9.9, 10.10, 11.11 and 12.12), {name} commits to hold at least {t["stock"]:,} units of Banana stock across its listings.

## Penalty terms

- Each breach of the minimum advertised price costs {name} {money(t["penalty"])}.
- A stock-out during a mega sale costs {name} {money(t["penalty"] // 2)} per day.
- Three breaches in a year let Banana end this agreement with 30 days' notice.
"""
    return doc_id, front_matter(meta) + "\n\n" + body


def pricing_policy(end: date) -> tuple[str, str]:
    rows = "\n".join(f"| {cat} | {int(lim * 100)}% |" for cat, lim in W.DISCOUNT_LIMIT.items())
    meta = {
        "doc_id": "POL-PRICING",
        "doc_type": "pricing_policy",
        "title": "Banana pricing policy",
        "vendor_id": None,
        "channel_id": None,
        "date": str(end - timedelta(days=600)),
        "access_level": "internal",
    }
    body = f"""# Banana pricing policy

This policy sets how deep Banana promos can go and who must approve them.

## Discount limits per category

| Category | Max discount |
| --- | --- |
{rows}

The limit is the total discount the customer sees, from all funders together.

## Approval rules

- Up to 10%: the channel manager approves.
- Above 10% and up to the category limit: the Head of Pricing approves.
- Any promo where Banana's share of the cost is above SGD 50,000: the Finance Director also approves.
- Any promo above the category limit needs an exception signed by the Finance Director.
- Every promo request must show the expected profit to Banana, not only the expected units.

## Profit rule

Banana judges a promo by its profit after all effects: baseline sales, sales taken from other channels, sales taken from substitute products, sales pulled forward from later weeks, and accessory sales that come with devices. A promo that grows units but loses money must not repeat without changes.

## Brand guidelines

- Always write product names in full, for example "BananaPhone 8 Lite".
- Do not use the words "free" or "lowest price ever".
- Show the list price next to the promo price.
- Do not discount BananaCare+ by more than 10%.
"""
    return "POL-PRICING", front_matter(meta) + "\n\n" + body


def brand_guide(end: date) -> tuple[str, str]:
    meta = {
        "doc_id": "PUB-PROMO-GUIDE",
        "doc_type": "brand_guideline",
        "title": "How Banana runs marketplace promos",
        "vendor_id": None,
        "channel_id": None,
        "date": str(end - timedelta(days=500)),
        "access_level": "public",
    }
    body = """# How Banana runs marketplace promos

This short guide is for partners and the public.

## Where Banana sells

Banana sells on OrangeMart and KiwiMall through authorised resellers, and directly on Banana Store Online.

## Mega sales

Banana joins the 9.9, 10.10, 11.11 and 12.12 mega sales on the marketplaces. Payday sales run on the 25th of each month.

## Who pays for a discount

A discount can be paid by Banana, by the reseller, by the marketplace as a voucher, or by a mix. Banana Store Online promos are paid by Banana only.

## Fair pricing

Resellers must not advertise Banana products below the agreed minimum price. Banana checks prices every day.
"""
    return "PUB-PROMO-GUIDE", front_matter(meta) + "\n\n" + body


def _channel_drop(sim: dict, s_i: int, c_i: int, days: range) -> float:
    """True % change in expected units vs the no-promo baseline over the days."""
    E = sim["E"][s_i, c_i, days.start : days.stop]
    B = sim["truth_base"][s_i, c_i, days.start : days.stop]
    if B.sum() <= 0:
        return 0.0
    return 100 * (E.sum() - B.sum()) / B.sum()


def campaign_review(
    p, truth: dict, sales: pd.DataFrame, sim: dict, cal: pd.DataFrame, end: date
) -> tuple[str, str]:
    prod = W.PRODUCT[p.sku]
    chan = W.CHANNEL_NAME[p.channel_id]
    vendor = W.VENDOR_NAME[p.vendor_id]
    mask = (
        (sales["sku"] == p.sku)
        & (sales["channel_id"] == p.channel_id)
        & (sales["date"] >= p.start_date)
        & (sales["date"] <= p.end_date)
    )
    units = int(sales.loc[mask, "units"].sum())
    revenue = float(sales.loc[mask, "gross_revenue"].sum())
    dates = list(cal["date"])
    s_idx, e_idx = dates.index(p.start_date), dates.index(p.end_date)
    days = range(s_idx, e_idx + 1)
    s_i, c_i = W.SKUS.index(p.sku), W.CHANNEL_IDS.index(p.channel_id)
    events = sorted(set(cal["event_name"].iloc[s_idx : e_idx + 1].dropna()))
    event = next((e for e in events if e in ("9.9", "10.10", "11.11", "12.12")), None)
    title_event = f" {event}" if event else ""
    title = f"Campaign review: {prod['name']} on {chan}{title_event} ({p.promo_id})"
    review_date = min(p.end_date + timedelta(days=21), end)
    profit = truth["promo_profit"]
    lift = truth["volume_lift_pct"]

    other_lines = []
    for c2, ch2 in enumerate(W.CHANNEL_IDS):
        if c2 == c_i or not sim["live"][s_i, c2, s_idx]:
            continue
        drop = _channel_drop(sim, s_i, c2, days)
        if drop < -2:
            where = f"the {chan}{title_event} promo" if event else f"the {chan} promo"
            other_lines.append(
                f"- Sales of the {prod['name']} on {W.CHANNEL_NAME[ch2]} dropped by about "
                f"{abs(drop):.0f}% during {where}."
            )
    for sub in W.substitutes_of(p.sku):
        s2 = W.SKUS.index(sub)
        if sim["live"][s2, c_i, s_idx]:
            drop = _channel_drop(sim, s2, c_i, days)
            if drop < -2:
                other_lines.append(
                    f"- Sales of the {W.PRODUCT[sub]['name']} on {chan} dropped by about "
                    f"{abs(drop):.0f}%, because shoppers chose the discounted {prod['name']}."
                )
    pf_drop = _channel_drop(sim, s_i, c_i, range(e_idx + 1, min(e_idx + 15, len(dates))))
    if pf_drop < -2:
        other_lines.append(
            f"- In the 14 days after the promo, sales of the {prod['name']} on {chan} were about "
            f"{abs(pf_drop):.0f}% below normal. Some shoppers bought early."
        )
    halo = truth["halo_units"]
    if halo:
        top = max(halo, key=halo.get)
        if halo[top] > 5:
            other_lines.append(
                f"- The promo also sold about {halo[top]:,.0f} extra {W.PRODUCT[top]['name']} units through the halo effect."
            )

    went_wrong, lessons = [], []
    if profit < 0:
        if p.banana_share >= 0.6:
            went_wrong.append(
                f"Banana paid {p.banana_share:.0%} of the discount, and the discount applied to every unit, including units that would have sold anyway."
            )
            lessons.append(
                "Ask the vendor or the platform to fund a larger share before we commit."
            )
        if lift >= 25:
            went_wrong.append(
                f"Volume grew by about {lift:.0f}%, so the promo looked like a success on the sales dashboard. After all effects it lost money."
            )
            lessons.append("Judge promos on profit after all effects, not on units.")
        if p.discount_pct >= 0.15:
            went_wrong.append(
                f"The {p.discount_pct:.0%} discount was deeper than this category needs."
            )
            lessons.append(
                "Test a smaller discount first. Check the break-even discount in the Simulator."
            )
        if not went_wrong:
            went_wrong.append(
                "The fixed cost and the discount cost were larger than the extra margin."
            )
            lessons.append("Cut the fixed cost or skip this promo slot.")
    else:
        went_wrong.append("Nothing major. The funding split kept Banana's cost low.")
        lessons.append("Repeat this funding split for similar promos.")
    if any("dropped" in line for line in other_lines):
        lessons.append("Count sales taken from other channels and substitutes before approving.")

    verdict = "made" if profit >= 0 else "lost"
    meta = {
        "doc_id": f"REV-{p.promo_id}",
        "doc_type": "campaign_review",
        "title": title,
        "vendor_id": p.vendor_id,
        "channel_id": p.channel_id,
        "date": str(review_date),
        "access_level": "internal",
        "promo_id": p.promo_id,
        "sku": p.sku,
    }
    body = f"""# {title}

## Summary

{vendor} ran a {p.discount_pct:.0%} {p.promo_type.lower()} on the {prod["name"]} on {chan} from {p.start_date} to {p.end_date}. Units were about {lift:.0f}% above baseline. After all effects, the promo {verdict} about {money(abs(profit))} for Banana.

## Key facts

- Promo: {p.promo_id}
- Product: {prod["name"]} ({p.sku})
- Channel: {chan}
- Vendor: {vendor}
- Dates: {p.start_date} to {p.end_date}
- Discount: {p.discount_pct:.0%}
- Funding: {funding_text(p)}
- Fixed cost: {money(p.fixed_cost)}
- Units sold during the promo: {units:,}
- Revenue during the promo: {money(revenue)}

## What happened

- Baseline: about {truth["baseline_units"]:,.0f} units would have sold without the promo.
- The promo sold about {truth["gross_incremental_units"]:,.0f} extra units before other effects.
- Discount cost to Banana: about {money(truth["discount_cost_banana"])}.
{chr(10).join(other_lines) if other_lines else "- We saw no clear effect on other channels or products."}

## What went wrong

{chr(10).join("- " + x for x in went_wrong)}

## Lessons

{chr(10).join("- " + x for x in dict.fromkeys(lessons))}
"""
    return meta["doc_id"], front_matter(meta) + "\n\n" + body


def write_documents(
    docs_dir: Path,
    fact_promo: pd.DataFrame,
    sales: pd.DataFrame,
    truth_by_id: dict,
    launches: dict,
    sim: dict,
    cal: pd.DataFrame,
) -> int:
    docs_dir.mkdir(parents=True, exist_ok=True)
    for f in docs_dir.glob("*.md"):
        f.unlink()
    end = cal["date"].iloc[-1]
    docs = [vendor_agreement(v, end) for v in ["V1", "V2", "V3", "V4"]]
    docs.append(pricing_policy(end))
    docs.append(brand_guide(end))
    # One review per large promo: the 25 promos with the most revenue.
    rev = (
        sales[sales["promo_id"] != ""]
        .groupby("promo_id")["gross_revenue"]
        .sum()
        .sort_values(ascending=False)
    )
    large = set(rev.index[:25])
    for p in fact_promo.itertuples(index=False):
        if p.promo_id in large:
            docs.append(campaign_review(p, truth_by_id[p.promo_id], sales, sim, cal, end))
    for doc_id, text in docs:
        (docs_dir / f"{doc_id}.md").write_text(text, encoding="utf-8")
    return len(docs)
