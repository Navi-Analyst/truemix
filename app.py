"""
app.py: the TrueMix dashboard (Streamlit, several pages).

Run from the project folder:  streamlit run app.py
Then open the address it prints (usually http://localhost:8501).

Pages (menu sections):
  Insights   Overview (home): headline numbers, where revenue came from, return per channel, channels table
             What changed: why revenue moved vs an earlier period, driver by driver (ranges across the models)
             What to do: one plain answer per channel, at most 3 actions, the analysis behind a button
             Ask TrueMix: questions in your own words, answered from the saved results (rules, no AI)
             Channel detail: one channel's answer, spend over time, response curve, each model, lift tests, checks
                             (opened from the menu or by clicking a channel's name on Overview / What to do)
             Model accuracy: error on hidden weeks vs a simple guess, actual vs predicted, what fit doesn't prove
             Experiments: lift tests on record, each model vs each test, which test would help most next
  Planning   Budget planner: your limits, shifts within the same budget, or where extra budget goes
  Data       Data preparation: files recognised, column mapping, issues found and what was decided (read-only)
             Data health: data-quality scorecard, spend and revenue trends, date coverage
             Business settings: profit margin (sets break-even), saved per client
             Open a results file: a client's dashboard from a file made on the analyst's PC (a private copy per tab)
  About      About this demo: the sample shop, where its data come from, what was planted, what it proves
  Run on this PC   Run (local mode only, started with TrueMix.bat): setup check and run everything with progress
Planned pages (Performance) are kept out of the menu until they exist (src/app/placeholders.py).

Roles (2026-12-22): the "View as" switch at the top (Marketer, the default; Analyst; Executive) shows each kind of user
their pages, opening on their home page (style.ROLE_PAGES / ROLE_HOME). "Show all pages" brings back the full menu;
hidden pages stay reachable by links. The numbers are the same in every view.

The app only reads files. Heavy models are trained elsewhere and their results saved,
so the app stays light enough for free hosting (see CLAUDE.md "Hosting plan").
"""

import streamlit as st

from src.app import style
from src.app.about import page as about
from src.app.accuracy import page as accuracy
from src.app.ask import page as ask
from src.core.errors import UserError
from src.app.budget_planner import page as budget_planner
from src.app.channel import page as channel
from src.app.data_health import page as data_health
from src.app.experiments import page as experiments
from src.app.overview import page as overview
from src.app.preparation import page as preparation
from src.app.results_file import page as open_results
from src.app.run import page as run_page
from src.app.settings import page as settings
from src.app.source_of_change import page as source_of_change
from src.app.what_to_do import page as what_to_do

st.set_page_config(page_title="TrueMix", page_icon=":material/insights:", layout="wide")
style.inject_css()      # the business look (colours and fonts are in .streamlit/config.toml)
style.brand()

# Every page: (menu section, url path, page function, title, icon). The role switch at the top decides which ones the
# menu shows and which one opens first; hidden pages stay reachable (links, "Show all pages").
PAGES = [
    ("Insights", "overview", overview, "Overview", ":material/space_dashboard:"),
    ("Insights", "source-of-change", source_of_change, "What changed", ":material/waterfall_chart:"),
    ("Insights", "what-to-do", what_to_do, "What to do", ":material/task_alt:"),
    ("Insights", "ask", ask, "Ask TrueMix", ":material/forum:"),
    ("Insights", "channel", channel, "Channel detail", ":material/query_stats:"),
    ("Insights", "accuracy", accuracy, "Model accuracy", ":material/verified:"),
    ("Insights", "experiments", experiments, "Experiments", ":material/science:"),
    ("Planning", "budget-planner", budget_planner, "Budget planner", ":material/account_balance_wallet:"),
    ("Data", "data-preparation", preparation, "Data preparation", ":material/cleaning_services:"),
    ("Data", "data-health", data_health, "Data health", ":material/monitor_heart:"),
    ("Data", "settings", settings, "Business settings", ":material/settings:"),
    ("Data", "open", open_results, "Open a results file", ":material/upload_file:"),
    ("About", "about", about, "About this demo", ":material/info:"),
]
if style.local_mode():                 # only when started on this PC with TrueMix.bat (src/local.py)
    PAGES.insert(0, ("Run on this PC", "run", run_page, "Run", ":material/play_circle:"))

role, show_all = style.role_bar()
menu, pages_by_path = style.build_menu(PAGES, role, show_all)
pages = st.navigation(menu, expanded=True)       # every page listed (no "View more")
if st.session_state.pop("role_go_home", False):  # the role was just switched: open its home page
    st.switch_page(pages_by_path[style.ROLE_HOME[role]])
try:
    pages.run()
except UserError as problem:          # a problem the user can fix: show it plainly on the page
    st.error(str(problem), icon=":material/error:")
