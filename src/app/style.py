"""
style.py: the app's business look, shared by every page (owner's decision 2026-12-16).

Colours, font and corner radius live in .streamlit/config.toml (light and dark). This file adds
what a theme file can't: bordered cards, status pills, lists, the page header with its context
line, the sidebar wordmark, friendly names and short money amounts, and chart styling.

  inject_css()                     once per run (app.py)
  brand()                          TrueMix wordmark at the top of the sidebar (app.py)
  client_picker()                  the one client selector, shared by every page
  header(title, subtitle, client)  page title + one quiet context line (client, target, break-even, data, update)
  client_label(client)             the client's display name (settings.json display_name)
  info_icon(text)                  a small (i) with a hover note
  card(key, title, subtitle)       a bordered card to put content in (use with `with`)
  pill(status) / verdict_pill(v)   status badges (HTML), always words + colour + symbol
  grouped_list(rows) / advice_list(rows)   lists with a badge (HTML)
  style_figure(fig)                restyle a plotly chart for the app (no title, light/dark aware)
  linked(text, href) / channel_link(client, c)   a link to another page (e.g. a channel's detail page)
  campaign_name(c), model_name(m), money(x)   how things are written for people
"""

import html
from pathlib import Path

import pandas as pd
import streamlit as st

LIGHT = {"bg": "#F5F6F8", "card": "#FFFFFF", "text": "#18212F", "text2": "#5B6576", "sep": "#E3E6EB",
         "grid": "rgba(24,33,47,0.08)", "shadow": "0 1px 2px rgba(16,24,40,0.04)",
         "green": "#13804B", "orange": "#B45309", "red": "#C2352B", "blue": "#2457C5", "accent_bg": "#EEF3FD"}
DARK = {"bg": "#0E131C", "card": "#161D29", "text": "#E6EAF0", "text2": "#9AA4B5", "sep": "#2A3342",
        "grid": "rgba(230,234,240,0.08)", "shadow": "none",
        "green": "#34C77B", "orange": "#F0A243", "red": "#F06B5F", "blue": "#6F9BFF", "accent_bg": "#1A2540"}

# Chart colours per platform (validated colour-blind-safe palette; dark mode uses its dark steps).
PLATFORM_LIGHT = {"google_ads": "#257de0", "meta_ads": "#f47230", "tiktok_ads": "#00b894", "ga4": "#6a4ce2"}
PLATFORM_DARK = {"google_ads": "#338ced", "meta_ads": "#e76624", "tiktok_ads": "#00a888", "ga4": "#9887ef"}

STATUS = {"pass": ("All good", "green"), "warn": ("Needs a look", "orange"), "fail": ("Needs fixes", "red"),
          "unknown": ("No margin set", "text2")}     # never green when the answer depends on a margin nobody gave

# Where the project lives (shown on the online demo: marketing review 2026-12-25 #1)
LINKS = {"Code on GitHub": "https://github.com/Navi-Analyst/truemix",
         "90-second tour": "https://youtu.be/VeMZHXlE0ro",
         "Write-up": "https://github.com/Navi-Analyst/truemix/blob/main/docs/WRITEUP.md"}


def project_links(sep=" · ", color=None):
    look = f' style="color:{color}"' if color else ""
    return sep.join(f'<a href="{url}" target="_blank"{look}>{html.escape(name)}</a>' for name, url in LINKS.items())

# How models are written for people (agreed 2026-12-16; internal names stay in the data).
# Model 2 reimplements Robyn's method in Python; it is not the R package, so never just "Robyn".
MODEL_NAMES = {"regression": "Simple baseline", "ridge": "Robyn method (Python version)",
               "pymc_mmm": "PyMC-Marketing", "pymc_mmm_uncalibrated": "PyMC-Marketing, without lift test",
               "pymc_mmm_uncalibrated_long": "PyMC-Marketing, without lift test (long run)",
               "meridian_mmm": "Google Meridian", "meridian_mmm_uncalibrated": "Google Meridian, without lift test",
               "consensus": "All models agree"}


def client_label(client):
    """How a client is written for people: settings.json "display_name", else the folder name tidied
    (acme_shop -> Acme Shop). The folder name stays the internal key."""
    from src.core.profiles import client_settings
    try:
        name = client_settings(client).get("display_name")
    except Exception:
        name = None
    from src.core.paths import is_opened
    if is_opened(client):                     # a results file opened in this tab: never mistaken for the client
        return f"{name or 'Results file'} (opened file)"
    return name or str(client).replace("_", " ").title()


def model_name(code):
    return MODEL_NAMES.get(code, code)


def campaign_name(code):
    """Search_NonBrand -> Search NonBrand (internal names stay in the data)."""
    return str(code).replace("_", " ")


def clean_names(text, campaigns):
    """Write every campaign name in a sentence the friendly way (Search_NonBrand -> Search NonBrand)."""
    for c in sorted(campaigns, key=len, reverse=True):
        text = str(text).replace(c, campaign_name(c))
    return text


def table(df, right=(), pills=None):
    """A clean HTML table (business style). right: columns aligned right (numbers);
    pills: {column: function(value) -> HTML} for badge (or link) columns."""
    pills = pills or {}
    head = "".join(f'<th class="{"r" if c in right else ""}">{html.escape(str(c))}</th>' for c in df.columns)
    body = ""
    for _, r in df.iterrows():
        cells = ""
        for c in df.columns:
            v = pills[c](r[c]) if c in pills else html.escape(str(r[c]))
            cells += f'<td class="{"r" if c in right else ""}">{v}</td>'
        body += f"<tr>{cells}</tr>"
    return f'<div class="cp-table-wrap"><table class="cp-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def local_mode():
    """True only when TrueMix was started on this PC by the launcher (python -m src.local / TrueMix.bat):
    the TRUEMIX_LOCAL switch is on, the server listens on this computer only, and it isn't the read-only
    online demo. Turns on the Run page (fixes, uploads, running models)."""
    import os
    if os.environ.get("TRUEMIX_LOCAL", "").strip() != "1" or read_only():
        return False
    return str(st.get_option("server.address") or "").strip() in ("127.0.0.1", "localhost", "::1")


def read_only():
    """True on the public online demo: every visitor shares one copy of the files, so nothing may be saved.
    Switched on by TRUEMIX_READ_ONLY = "1" in the app's secrets on Streamlit Cloud (root-level secrets are
    also environment variables). On your own PC it is off."""
    import os
    if os.environ.get("TRUEMIX_READ_ONLY", "").strip() in ("1", "true", "yes"):
        return True
    try:
        return str(st.secrets.get("TRUEMIX_READ_ONLY", "")).strip() in ("1", "true", "yes")
    except Exception:                                                   # no secrets file at all: a normal local run
        return False


READ_ONLY_NOTE = "This is the online demo, so saving is switched off. Your changes still apply on this page while you're here."


def money(x, digits=None):
    """Short money amounts: 219339 -> $219K, 1234567 -> $1.23M, 950 -> $950."""
    a = abs(float(x))
    sign = "−" if x < 0 else ""
    if a >= 1e6:
        return f"{sign}${a / 1e6:.{2 if digits is None else digits}f}M"
    if a >= 1e4:
        return f"{sign}${a / 1e3:.0f}K"
    if a >= 1e3:
        return f"{sign}${a / 1e3:.{1 if digits is None else digits}f}K"
    return f"{sign}${a:,.0f}"


def is_dark():
    theme = getattr(st.context, "theme", None)
    return getattr(theme, "type", None) == "dark"


def colors():
    return DARK if is_dark() else LIGHT


# How platforms are written for people (internal codes stay in the data).
PLATFORM_NAMES = {"google_ads": "Google Ads", "meta_ads": "Meta Ads", "tiktok_ads": "TikTok Ads", "ga4": "GA4",
                  "promotions": "Promotions", "lift_tests": "Lift tests"}


def platform_name(code):
    return PLATFORM_NAMES.get(code, code)


def platform_colors():
    """Colour per platform, keyed by both the internal code and the display name."""
    base = PLATFORM_DARK if is_dark() else PLATFORM_LIGHT
    return {**base, **{PLATFORM_NAMES[k]: v for k, v in base.items()}}


def inject_css():
    c = colors()
    st.markdown(f"""<style>
    .block-container {{ padding-top: 1.6rem; max-width: 1240px; }}
    h1 {{ letter-spacing: -0.01em; margin-bottom: 0 !important; padding-bottom: 0 !important; }}
    [class*="st-key-card_"] {{
        background: {c['card']}; border-radius: 10px; padding: 16px 20px 12px; box-shadow: {c['shadow']};
        border: 1px solid {c['sep']};
    }}
    [data-testid="stMetric"] {{
        background: {c['card']}; border-radius: 10px; padding: 12px 16px; box-shadow: {c['shadow']};
        border: 1px solid {c['sep']} !important;
    }}
    [data-testid="stMetricLabel"] p {{ color: {c['text2']}; font-size: 0.76rem; font-weight: 600;
                                       text-transform: uppercase; letter-spacing: 0.04em; }}
    [data-testid="stMetricValue"] {{ font-variant-numeric: tabular-nums; }}
    .cp-sub {{ color: {c['text2']}; font-size: 0.92rem; margin: 2px 0 6px; }}
    .cp-context {{ display: flex; flex-wrap: wrap; gap: 4px 8px; margin: 0 0 18px; padding: 0 0 14px;
                   border-bottom: 1px solid {c['sep']}; font-size: 0.8rem; color: {c['text2']}; }}
    .cp-context b {{ color: {c['text']}; font-weight: 600; }}
    .cp-context .dot {{ opacity: 0.5; }}
    .cp-help {{ position: relative; display: inline-grid; place-items: center; width: 15px; height: 15px;
                margin-left: 7px; border-radius: 50%; border: 1px solid {c['text2']}; color: {c['text2']};
                font: italic 600 10px Georgia, serif; vertical-align: 2px; cursor: help; }}
    .cp-help:hover::after, .cp-help:focus::after {{
        content: attr(data-tip); position: absolute; left: 50%; top: 22px; transform: translateX(-50%); z-index: 50;
        width: max-content; max-width: 320px; padding: 8px 10px; border-radius: 6px; background: {c['text']};
        color: {c['bg']}; font: normal 400 0.78rem/1.4 Inter, 'Segoe UI', sans-serif; white-space: normal;
        box-shadow: 0 4px 12px rgba(0,0,0,0.15); }}
    [data-testid="stHeader"] {{ background: transparent; }}
    [data-testid="stDecoration"] {{ display: none; }}
    .cp-card-title {{ font-weight: 650; font-size: 0.98rem; color: {c['text']}; margin: 0; }}
    .cp-card-sub {{ color: {c['text2']}; font-size: 0.82rem; margin: 2px 0 8px; }}
    .cp-pill {{ display: inline-flex; align-items: center; gap: 6px; padding: 2px 9px; border-radius: 6px;
                font-size: 0.76rem; font-weight: 600; white-space: nowrap; }}
    .cp-pill i {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; }}
    .cp-list {{ list-style: none; margin: 4px 0 0; padding: 0; }}
    .cp-list li {{ display: grid; grid-template-columns: 1fr auto 2.4rem; gap: 12px; align-items: center;
                   padding: 10px 2px; border-bottom: 1px solid {c['sep']}; }}
    .cp-list li:last-child {{ border-bottom: none; }}
    .cp-advice li {{ grid-template-columns: 1fr auto 3.2rem; }}
    .cp-list b {{ font-weight: 600; color: {c['text']}; display: block; font-size: 0.9rem; }}
    .cp-list small {{ color: {c['text2']}; font-size: 0.8rem; }}
    .cp-list .n {{ text-align: right; font-variant-numeric: tabular-nums; color: {c['text2']}; }}
    .cp-table-wrap {{ overflow-x: auto; margin: 4px 0 6px; }}
    .cp-table {{ width: 100%; border-collapse: collapse; font-size: 0.86rem; border: none !important; }}
    .cp-table th, .cp-table td {{ border-left: none !important; border-right: none !important; border-top: none !important; }}
    .cp-table th {{ text-align: left; font-weight: 600; font-size: 0.74rem; text-transform: uppercase;
                    letter-spacing: 0.04em; color: {c['text2']}; padding: 8px 10px; border-bottom: 1px solid {c['sep']}; }}
    .cp-table td {{ padding: 9px 10px; border-bottom: 1px solid {c['sep']}; color: {c['text']}; }}
    .cp-table tr:last-child td {{ border-bottom: none; }}
    .cp-table tbody tr:hover td {{ background: {c['accent_bg']}; }}
    .cp-table .r {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .cp-headline {{ font-size: 1.05rem; line-height: 1.5; color: {c['text']}; margin: 0 0 14px; padding: 12px 16px;
                    background: {c['accent_bg']}; border-left: 3px solid {c['blue']}; border-radius: 6px; }}
    .cp-link {{ color: inherit !important; text-decoration: none; border-bottom: 1px dotted {c['text2']}; }}
    .cp-link:hover {{ color: {c['blue']} !important; border-bottom-color: {c['blue']}; }}
    .cp-brand {{ display: flex; align-items: center; gap: 10px; padding: 2px 0 10px; }}
    .cp-brand .mark {{ width: 30px; height: 30px; border-radius: 7px; background: #2F6BFF; color: #fff;
                       display: grid; place-items: center; font-weight: 800; font-size: 15px; }}
    .cp-brand .name {{ font-weight: 700; font-size: 1.15rem; letter-spacing: -0.01em; line-height: 1.1; }}
    .cp-brand .tag {{ font-size: 0.72rem; opacity: 0.7; }}
    </style>""", unsafe_allow_html=True)


def brand():
    """The TrueMix logo above the menu (a small icon when the sidebar is closed)."""
    root = Path(__file__).resolve().parents[2] / "assets"
    st.logo(str(root / "truemix_logo.svg"), icon_image=str(root / "truemix_icon.svg"), size="large")
    st.sidebar.caption("Marketing mix measurement")
    if read_only():                                    # the online demo: where the code, tour and write-up are
        st.sidebar.markdown(f'<p class="cp-card-sub">{project_links("<br>", color="#C9D3E3")}</p>', unsafe_allow_html=True)


CLIENT_WIDGET = "client_pick"          # the sidebar selector; session_state["client"] holds the choice itself


def client_picker():
    """The one client selector (sidebar), shared by every page so the choice follows you around.
    The choice lives in session_state["client"], which is not a widget key: each page's selector is a new widget to
    Streamlit and briefly reports its default after a page change, so a widget-held choice fell back to the demo
    (found 2026-12-23). The selector only shows the choice, and changes it when the person picks another client."""
    from src.core.paths import CLIENTS_DIR, list_clients
    clients = list_clients()
    opened = st.session_state.get("opened_client")        # a results file opened in this tab (results_file.py)
    if opened and (CLIENTS_DIR / opened).is_dir():
        from src.app.results_file import touch
        clients = [opened] + clients                        # only this tab ever sees it
        touch(opened)
    elif opened:                                            # removed (closed, unused for hours, or a restart)
        st.session_state.pop("opened_client", None)
    wanted = st.query_params.get("client")          # a link from another page (?client=...) on a fresh visit
    if st.session_state.get("client") not in clients:
        st.session_state["client"] = (wanted if wanted in clients else
                                      "demo_ecommerce" if "demo_ecommerce" in clients else clients[0])
    current = st.session_state["client"]
    if st.session_state.get(CLIENT_WIDGET, current) != current:
        del st.session_state[CLIENT_WIDGET]          # stale (another page's selector, or set by code): show the choice

    def picked():
        st.session_state["client"] = st.session_state[CLIENT_WIDGET]
    st.sidebar.selectbox("Client", clients, index=clients.index(current), key=CLIENT_WIDGET,
                         format_func=client_label, on_change=picked)
    return st.session_state["client"]


def _context(client):
    """One quiet line under the title: who, what is measured, break-even, data period, last update.
    Read from saved files; quietly skipped if missing (the header must never break a page)."""
    from src.core.paths import client_paths
    from src.core.profiles import break_even, choose_target
    parts = [f"<b>{html.escape(client_label(client))}</b>"]
    try:
        target, info = choose_target(client)
        parts.append(f"{html.escape(info['result_name'].capitalize())} measured on your site")
        be = break_even(client, target)
        if be["value"] is not None:
            note = f"at a {be['margin']:.0%} margin" if be["margin"] else "no margin set"
            parts.append(f"Break-even <b>${be['value']:.2f}</b> per $1 ({note})")
        from src.core.profiles import client_settings
        code = str(client_settings(client).get("currency") or "USD").upper()
        if code != "USD":
            parts.append(f"Amounts in <b>{html.escape(code)}</b>")
        site = client_paths(client)["standard"] / "site_daily.csv"
        if site.exists():
            dates = pd.to_datetime(pd.read_csv(site, usecols=["date"])["date"])
            end = dates.max()
            parts.append(f"Data {dates.min().day} {dates.min():%b %Y} – {end.day} {end:%b %Y}")
        log = client_paths(client)["results"] / "refresh_log.csv"
        if log.exists():
            last = pd.Timestamp(pd.read_csv(log)["refreshed_at"].iloc[-1])
            parts.append(f"Updated {last.day} {last:%b %Y}")
    except Exception:
        pass
    return '<div class="cp-context">' + '<span class="dot">·</span>'.join(f"<span>{p}</span>" for p in parts) + "</div>"


def header(title, subtitle, client=None):
    st.title(title)
    st.markdown(f'<p class="cp-sub">{html.escape(subtitle)}</p>', unsafe_allow_html=True)
    if client:
        st.markdown(_context(client), unsafe_allow_html=True)


def info_icon(text):
    """A small (i) that shows `text` when you point at it (for explanations that would clutter the page)."""
    return f'<span class="cp-help" tabindex="0" data-tip="{html.escape(text, quote=True)}">i</span>'


def card(key, title=None, subtitle=None, help=None):
    """A bordered card. Use:  with card("trends", "Trends", "short line", help="longer note"):  st.plotly_chart(...)
    Keep `subtitle` to one short line; anything longer goes in `help` (shown on hover)."""
    box = st.container(key=f"card_{key}")
    if title:
        box.markdown(f'<p class="cp-card-title">{html.escape(title)}{info_icon(help) if help else ""}</p>'
                     + (f'<p class="cp-card-sub">{html.escape(subtitle)}</p>' if subtitle else ""),
                     unsafe_allow_html=True)
    return box


def pill(status):
    label, tone = STATUS[status]
    col = colors()[tone]
    return (f'<span class="cp-pill" style="color:{col};background:{col}1f">'
            f'<i style="background:{col}"></i>{label}</span>')


# Channel advice (src/measurement/trust.py channel_advice): words + colour + a symbol, never colour alone.
VERDICT = {"grow": ("Room to grow", "green", "▲"), "trim": ("Consider trimming", "orange", "▼"),
           "keep": ("Keep as is", "text2", "●"), "wait": ("Don't move money yet", "red", "!"),
           "paused": ("Paused", "text2", "–"),
           # Budget planner shifts (src/app/budget_planner.py)
           "more": ("Move money in", "green", "▲"), "less": ("Move money out", "orange", "▼"),
           "same": ("No change", "text2", "●")}


def verdict_pill(verdict):
    label, tone, mark = VERDICT[verdict]
    col = colors()[tone]
    return (f'<span class="cp-pill" style="color:{col};background:{col}1f">'
            f'<b style="font-weight:700">{mark}</b>{html.escape(label)}</span>')


def advice_list(rows):
    """rows: dicts with title, detail, verdict and share (text); optional href makes the title a link."""
    items = "".join(f'<li><span><b>{linked(r["title"], r.get("href"))}</b><small>{html.escape(r["detail"])}</small></span>'
                    f'{verdict_pill(r["verdict"])}<span class="n">{r["share"]}</span></li>' for r in rows)
    return f'<ul class="cp-list cp-advice">{items}</ul>'


def linked(text, href=None):
    """Escaped text, as a link to another page of the app when href is given. A link inside the app carries the
    client and the role (?client=...&role=...), so opening it keeps the same view."""
    text = html.escape(str(text))
    return f'<a class="cp-link" href="{html.escape(_keep_view(href), quote=True)}" target="_self">{text}</a>' if href else text


def _keep_view(href):
    from urllib.parse import parse_qsl, urlencode
    if "://" in href:
        return href
    path, _, query = href.partition("?")
    params = dict(parse_qsl(query))
    client = st.session_state.get("client")
    if client and "client" not in params:
        params["client"] = client
    params.setdefault("role", role())
    return f"{path}?{urlencode(params)}"


# ---------------------------------------------------------------- roles (2026-12-22, owner's request)
# The switch at the top of every page shows each kind of user the pages they care about. Only the menu changes:
# every page stays reachable (links, "Show all pages"), and the numbers and advice are the same for everyone.
ROLES = ("Executive", "Marketer", "Analyst")
DEFAULT_ROLE = "Executive"     # what a first-time visitor (e.g. a hiring manager) sees: the one-screen summary (owner, 2026-12-25)
ROLE_PAGES = {                 # url paths shown in the menu, in this order; None = every page
    "Marketer": ("what-to-do", "channel", "budget-planner", "experiments", "ask", "run", "about"),
    "Analyst": None,
    "Executive": ("overview", "source-of-change", "what-to-do", "budget-planner", "about"),
}
ROLE_HOME = {"Marketer": "what-to-do", "Analyst": "overview", "Executive": "overview"}
ROLE_HELP = {"Marketer": "One plain answer per channel, the budget planner and tests.",
             "Analyst": "Every page: models, accuracy, data preparation and checks.",
             "Executive": "One-screen summary, what changed, what to do, and the budget."}


START = "start"                # the hidden page at the app's own address: it opens the view's home page


def build_menu(pages, role_name, show_all=False):
    """The menu for one view. pages: (section, url path, page function, title, icon). Every page keeps its own
    address in every view (a link to /overview always works; marketing review 2026-12-23 #1): the app's bare address
    is a hidden start page that forwards to the view's home page. Returns (menu for st.navigation, {path: page})."""
    shown = None if show_all else ROLE_PAGES[role_name]
    order = {p: i for i, p in enumerate(shown or [])}
    menu, by_path, titles = {}, {}, {}
    for section, path, fn, title, icon in sorted(pages, key=lambda p: order.get(p[1], len(order))):
        titles[path] = title
        visible = shown is None or path in shown
        page = st.Page(fn, title=title, icon=icon, url_path=path, visibility="visible" if visible else "hidden")
        menu.setdefault(section if shown is None else "", []).append(page)   # a role's pages: one list, no headers
        by_path[path] = page
    home = by_path[ROLE_HOME[role_name]]
    start = st.Page(lambda: st.switch_page(home), title=titles[ROLE_HOME[role_name]], url_path=START, default=True,
                    visibility="hidden")
    next(iter(menu.values())).append(start)
    return menu, by_path


def role():
    """The role chosen in this browser tab (a link's ?role=... on a fresh visit), else the default."""
    if st.session_state.get("role") not in ROLES:
        wanted = str(st.query_params.get("role", "")).capitalize()
        st.session_state["role"] = wanted if wanted in ROLES else DEFAULT_ROLE
    return st.session_state["role"]


def _role_changed():
    picked = st.session_state.get("role_pick")
    if picked in ROLES:
        st.session_state["role"] = picked
        st.session_state["role_go_home"] = True       # app.py opens the new role's home page
    else:                                   # clicking the selected role again would clear it: keep the role
        st.session_state["role_pick"] = st.session_state["role"]


def role_bar():
    """The 'View as' switch and 'Show all pages', at the top of every page. Returns (role, show_all).
    Kept for this browser tab only (and in the address, so a link opens the same view); never saved to the
    client's settings: the online app is one shared copy."""
    current = role()
    if st.session_state.get("role_pick") not in ROLES:
        st.session_state["role_pick"] = current
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.segmented_control("View as", ROLES, key="role_pick", on_change=_role_changed,
                           help=" · ".join(f"{r}: {ROLE_HELP[r]}" for r in ROLES))
    show_all = right.toggle("Show all pages", key="show_all_pages", help="Bring back every page in the menu.")
    if st.query_params.get("role") != current:
        st.query_params["role"] = current
    return current, show_all


def channel_link(client, campaign):
    """The address of the Channel detail page for one channel (?client=...&channel=...)."""
    from urllib.parse import quote
    return f"channel?client={quote(str(client))}&channel={quote(str(campaign))}"


def grouped_list(rows, stacked=False):
    """rows: dicts with title, detail, status (pass/warn/fail) and count.
    stacked: the badge sits on the title line and the detail runs the full width below (narrow cards)."""
    if stacked:
        items = "".join(f'<li style="display:block"><div><b>{html.escape(r["title"])}</b> '
                        f'{pill(r["status"]) if r.get("status") else ""}</div>'
                        f'<small style="display:block;margin-top:.2rem">{html.escape(r["detail"])}</small></li>'
                        for r in rows)
        return f'<ul class="cp-list">{items}</ul>'
    items = "".join(f'<li><span><b>{html.escape(r["title"])}</b><small>{html.escape(r["detail"])}</small></span>'
                    f'{pill(r["status"]) if r.get("status") else "<span></span>"}<span class="n">{r["count"]}</span></li>' for r in rows)
    return f'<ul class="cp-list">{items}</ul>'


def style_figure(fig, height=None):
    """Make a chart from src/visuals sit inside a card: no title (the card has one), transparent
    background, soft grid, colours that read in light and dark mode."""
    c = colors()
    fig.update_layout(title=None, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=c["text2"]), margin=dict(l=4, r=4, t=36, b=8),
                      legend=dict(font=dict(color=c["text2"]), y=1.12), hoverlabel=dict(font_size=13))
    fig.update_xaxes(gridcolor=c["grid"], linecolor=c["sep"], tickfont=dict(color=c["text2"]), zeroline=False)
    fig.update_yaxes(gridcolor=c["grid"], linecolor=c["sep"], tickfont=dict(color=c["text2"]), zeroline=False)
    if height:
        fig.update_layout(height=height)
    return fig
