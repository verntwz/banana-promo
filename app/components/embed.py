"""Embed our own HTML+JS (never user or LLM HTML) in an iframe, on old and new Streamlit."""

from __future__ import annotations

import streamlit as st


def html_iframe(html: str, height: int) -> None:
    if hasattr(st, "iframe"):
        st.iframe(html, height=max(height, 1))
    else:  # Streamlit before st.iframe existed
        import streamlit.components.v1 as components

        components.html(html, height=height)
