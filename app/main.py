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

# Top navigation, like the design mockup. Pages are plain words, no icons.
pages = [
    st.Page("views/simulator.py", title="Simulator", default=True),
    st.Page("views/compare.py", title="Compare"),
    st.Page("views/post_mortem.py", title="Post-mortem"),
    st.Page("views/copilot.py", title="Copilot"),
    st.Page("views/validation.py", title="Validation"),
]
nav = st.navigation(pages, position="top")
nav.run()
