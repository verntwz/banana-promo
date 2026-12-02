"""Banana Promo Lab: Streamlit entry point. Run with `make app`."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="Banana Promo Lab", page_icon="🍌", layout="wide")

from app import demo  # noqa: E402

demo.password_gate()

pages = {
    "Decide": [
        st.Page("views/simulator.py", title="Promo Simulator", icon="🧮", default=True),
        st.Page("views/compare.py", title="Compare scenarios", icon="⚖️"),
        st.Page("views/post_mortem.py", title="Post-mortem", icon="🔎"),
    ],
    "Ask": [st.Page("views/copilot.py", title="Promo Copilot", icon="💬")],
    "Trust": [st.Page("views/validation.py", title="Validation", icon="✅")],
}
nav = st.navigation(pages)
with st.sidebar:
    st.markdown("### 🍌 Banana Promo Lab")
    st.caption(
        "Is this promo worth the cost? The Simulator gives the numbers. "
        "The Copilot makes them easy to ask about."
    )
    if st.button(
        "▶ Take the tour", width="stretch", help="A one-minute guided walk through the Simulator."
    ):
        st.session_state["tour_force"] = True
        st.session_state["tour_nonce"] = st.session_state.get("tour_nonce", 0) + 1
        if nav.title != "Promo Simulator":
            st.switch_page("views/simulator.py")
    st.caption("All names and data are fictional.")
nav.run()
