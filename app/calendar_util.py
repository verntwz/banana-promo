"""Calendar features for any date, including dates after the data ends."""

from __future__ import annotations

import pandas as pd

from data import world as W


def rule_based_event(d: pd.Timestamp) -> str:
    if (d.month, d.day) in W.MEGA_EVENTS:
        return W.MEGA_EVENTS[(d.month, d.day)]
    if d.day == 25:
        return "Payday"
    lny = W.LUNAR_NEW_YEAR.get(d.year)
    if lny is not None and -2 <= (d - pd.Timestamp(lny)).days <= 4:
        return "Lunar New Year"
    return "none"


def calendar_for(dates, known: pd.DataFrame | None = None) -> pd.DataFrame:
    """Return date, day_of_week, month, event_name for the dates.

    Uses the dim_calendar rows when they exist and the same rules as the generator after that.
    """
    dates = pd.to_datetime(pd.Series(list(dates)))
    out = pd.DataFrame({"date": dates})
    out["day_of_week"] = out["date"].dt.isocalendar().day.astype(int)
    out["month"] = out["date"].dt.month
    out["event_name"] = [rule_based_event(d) for d in out["date"]]
    if known is not None and len(known):
        k = known[["date", "event_name"]].copy()
        k["date"] = pd.to_datetime(k["date"])
        k["event_name"] = k["event_name"].fillna("none")
        m = out.merge(k, on="date", how="left", suffixes=("", "_known"))
        out["event_name"] = m["event_name_known"].fillna(m["event_name"]).to_numpy()
    return out
