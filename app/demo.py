"""Demo mode for sharing the app with a link.

Settings (in .env):
- DEMO_MODE=1            turn demo mode on (welcome banner, limits)
- DEMO_PASSWORD=...      if set, visitors must enter it first
- DEMO_MAX_QUESTIONS=25  Copilot questions per visitor that use the LLM
- DEMO_DAILY_LIMIT=300   Copilot questions per day, all visitors together, that use the LLM

After a limit, the Copilot keeps working in offline mode (rules and templates).
"""

from __future__ import annotations

import hmac
import json
import os
import threading
from datetime import date

import streamlit as st

from app import config, llm

_LOCK = threading.Lock()


def enabled() -> bool:
    return os.environ.get("DEMO_MODE", "0") == "1"


def password_gate() -> None:
    """Stop the page until the visitor enters the demo password (if one is set)."""
    pw = os.environ.get("DEMO_PASSWORD", "")
    if not pw or st.session_state.get("demo_ok"):
        return
    st.markdown("<div style='height:8vh'></div>", unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid, st.container(border=True):
        st.markdown("## 🍌 Banana Promo Lab")
        st.markdown(
            "Is this promo worth the cost? A portfolio project with a promo simulator and an AI copilot. "
            "All names and data are fictional."
        )
        with st.form("gate"):
            given = st.text_input(
                "Password", type="password", placeholder="From the link you were sent"
            )
            if st.form_submit_button("Open the app", type="primary", width="stretch"):
                if hmac.compare_digest(given.encode(), pw.encode()):
                    st.session_state.demo_ok = True
                    st.rerun()
                st.error("That password is not right.")
    st.stop()


def _usage_path():
    return config.cache_dir() / "demo_usage.json"


def _read() -> dict:
    try:
        return json.loads(_usage_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def use_llm_for_next_question() -> tuple[bool, str]:
    """Count one Copilot question. Return (use_llm, note for the visitor)."""
    if not enabled() or not llm.available():
        return True, ""
    per_visitor = int(os.environ.get("DEMO_MAX_QUESTIONS", "25"))
    per_day = int(os.environ.get("DEMO_DAILY_LIMIT", "300"))
    asked = st.session_state.get("demo_asked", 0)
    if asked >= per_visitor:
        return False, (
            f"You have used your {per_visitor} AI questions for this visit, so this answer uses "
            "simple rules instead of the language model."
        )
    with _LOCK:
        data = _read()
        today = str(date.today())
        n = data.get(today, 0)
        if n >= per_day:
            return (
                False,
                "The demo reached its daily limit, so this answer uses simple rules instead of the language model.",
            )
        _usage_path().write_text(json.dumps({today: n + 1}), encoding="utf-8")
    st.session_state.demo_asked = asked + 1
    return True, ""


def welcome(page: str) -> None:
    """A short, dismissible welcome card for visitors."""
    if not enabled() or st.session_state.get(f"welcome_closed_{page}"):
        return
    text = {
        "simulator": (
            "👋 **Welcome!** This page answers one question: *is this promo worth the cost?* "
            "Try **Start from → a past promo marked “lost money”**: many of them grew units a lot "
            "and still lost money. Then open **🕸️ Impact map** to see why. "
            "Use **▶ Take the tour** in the sidebar for a one-minute walkthrough."
        ),
        "copilot": (
            "👋 **Ask anything about the promos in plain English.** Click a suggested question to start. "
            "Under each answer, open **🔍 How I got this** to see the route, the SQL or graph query, "
            "and the sources. The model runs on a local GPU, so answers can take a few seconds."
        ),
    }[page]
    c1, c2 = st.columns([10, 1.3], vertical_alignment="center")
    c1.info(text)
    if c2.button("Hide", key=f"close_welcome_{page}", help="Hide this message", width="stretch"):
        st.session_state[f"welcome_closed_{page}"] = True
        st.rerun()
