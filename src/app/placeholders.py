"""
placeholders.py: pages that are planned but not built yet. Each says what it will show
and which roadmap step builds it, so a visitor sees the full shape of the tool.
"""

import streamlit as st

from src.app import style

PLANNED = {
    "Performance": ("What did each campaign spend and earn, and how does that compare with what the "
                    "platforms claim? Spend, revenue and platform-reported ROAS over time, by platform "
                    "and campaign.", "after the What to do page (roadmap step 8)"),
}


def placeholder(name):
    """A page function for a planned page."""
    def page():
        what, when = PLANNED[name]
        style.header(name, "Coming soon")
        with style.card(f"soon_{page.__name__}", "What this page will show"):
            st.info(f"**Coming soon.** {what}")
            st.caption(f"Planned: {when}.")
    page.__name__ = name.lower().replace(" ", "_")   # Streamlit uses the function name for the page address
    return page
