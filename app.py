"""Matekos Illusztrátor - web interface.

    python start_app.py        (or double-click start_app.bat)

Layout: a header band (title, available credits), a category selector, the task box with an
optional own solution, the "Generál!" button, and the result as a thread: the figure with its
actions, then every modification and its new figure. The sidebar lists the user's own figures;
"Könyvtár" opens all figures of all users. Interface texts are Hungarian; code and logs English.

Settings for hosting (environment variables or Streamlit secrets):
  ANTHROPIC_API_KEY    the API key (required)
  APP_PASSWORD         if set, the page asks for a name and this password first
  ANTHROPIC_ADMIN_KEY  optional: the credit counter then uses the organization's billed costs
"""
import datetime
import glob
import json
import os
import re
import shutil
import uuid
from types import SimpleNamespace

import streamlit as st


def _reload_changed_modules():
    """After an update is pushed, the server reruns this page but keeps the program's own modules in
    memory in their old version until a restart; a new page calling a new function of an old module then
    fails. So: if any of them changed on disk since it was loaded, reload them all (in dependency order)."""
    import importlib
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    order = ["expr", "geometry", "constraints", "fields", "render", "venn", "solid", "engine", "store", "editor",
             "billing", "llm_providers", "pipeline_core"]
    seen = getattr(sys, "_mi_module_mtimes", {})
    stamps = {m: os.path.getmtime(os.path.join(here, m + ".py")) for m in order
              if os.path.exists(os.path.join(here, m + ".py"))}
    stale = [m for m in order if m in sys.modules and m in seen and stamps.get(m) != seen[m]]
    if stale:
        for m in order:
            if m in sys.modules:
                importlib.reload(sys.modules[m])
        st.session_state.pop("store", None)            # built from the old module
    sys._mi_module_mtimes = stamps


_reload_changed_modules()

import store as _store                                  # noqa: E402
from billing import balance                             # noqa: E402
from fields import FIELD_HELP, FIELDS                   # noqa: E402
from pipeline_core import edit_figure, illustrate_task, load_config   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results", "web")
NAME = "abra"
RED = "#DA291C"
FIELD_ORDER = ["geometry", "3d", "functions", "numberline", "graphs", "sets"]
FIELD_ICON = {"geometry": ":material/change_history:", "3d": ":material/deployed_code:",
              "functions": ":material/show_chart:", "numberline": ":material/linear_scale:",
              "graphs": ":material/hub:", "sets": ":material/join_inner:"}

st.set_page_config(page_title="Matekos Illusztrátor", page_icon=":material/functions:", layout="wide")

CSS = f"""
<style>
/* header band */
/* less empty space above the header (Streamlit's own top bar, with the sidebar toggle, stays) */
[data-testid="stMainBlockContainer"], .block-container {{ padding-top: 2.4rem !important; }}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stDecoration"] {{ display: none; }}
.st-key-topband {{ border-bottom: 3px solid {RED}; padding: 0 0 .5rem 0; margin-bottom: 1rem; }}
.mi-title {{ text-align: center; font-family: "Inter", "Segoe UI", "Helvetica Neue", Arial, sans-serif;
            font-size: 1.9rem !important; font-weight: 400; color: {RED}; margin: 0; letter-spacing: -.01em;
            line-height: 1.15; }}
.st-key-taskcard {{ background: #F6F6F6; border-left: 4px solid {RED}; border-radius: 6px; padding: .7rem .9rem;
    margin: 0 0 .8rem 0; }}
.mi-task {{ background: #F6F6F6; border-left: 4px solid {RED}; border-radius: 6px; padding: .7rem .9rem;
           margin: 0 0 .8rem 0; white-space: pre-wrap; }}
.mi-deco {{ display: flex; align-items: center; height: 100%; }}
.mi-credit {{ text-align: right; line-height: 1.15; }}
.mi-credit .num {{ font-size: 1.7rem; font-weight: 700; color: {RED}; }}
.mi-credit .lbl {{ font-size: .82rem; color: #555; }}
/* category selector: one light pill, the chosen tab a red pill with white text */
.st-key-catbar {{ background: #F1F1F1; border-radius: 999px; padding: 5px 8px; }}
.st-key-catbar [data-testid="stHorizontalBlock"] {{ gap: .3rem; }}
.st-key-catbar button {{ border-radius: 999px !important; border: none !important; box-shadow: none !important;
                        min-height: 2.4rem; font-weight: 600; }}
.st-key-catbar button[kind="secondary"], .st-key-catbar [data-testid="stBaseButton-secondary"] {{
    background: transparent !important; color: #333 !important; }}
.st-key-catbar button[kind="secondary"]:hover, .st-key-catbar [data-testid="stBaseButton-secondary"]:hover {{
    background: #E4E4E4 !important; }}
.st-key-catbar button[kind="primary"], .st-key-catbar [data-testid="stBaseButton-primary"] {{
    background: {RED} !important; color: #FFFFFF !important; }}
.mi-subfields {{ text-align: center; color: #555; font-size: .95rem; margin: .5rem 0 1rem 0; }}
/* background selector: a compact pill like the category selector, left aligned beside the button */
.st-key-pillrow, .st-key-pillrow_rs {{ gap: .6rem; flex-wrap: wrap; }}
/* background / colour selectors: two buttons in a light grey pill; the chosen one is a primary button */
.st-key-bgbar, .st-key-colbar {{ background: #F1F1F1; border-radius: 999px; padding: 4px !important;
    flex: 0 0 auto !important; flex-wrap: nowrap !important; gap: .2rem !important; width: fit-content !important; }}
.st-key-bgbar button, .st-key-colbar button {{ border-radius: 999px !important; border: none !important;
    box-shadow: none !important; min-height: 2.2rem; font-weight: 600; white-space: nowrap;
    padding: .2rem .9rem !important; width: 10.5rem !important; justify-content: center !important; }}
.st-key-bgbar [data-testid="stBaseButton-secondary"], .st-key-colbar [data-testid="stBaseButton-secondary"] {{
    background: transparent !important; color: #333 !important; }}
.st-key-bgbar [data-testid="stBaseButton-secondary"]:hover, .st-key-colbar [data-testid="stBaseButton-secondary"]:hover {{
    background: #E4E4E4 !important; }}
.st-key-bgbar [data-testid="stBaseButton-primary"], .st-key-colbar [data-testid="stBaseButton-primary"] {{
    background: {RED} !important; color: #FFFFFF !important; }}
.st-key-genbtn, .st-key-rsbtn {{ display: flex; justify-content: flex-end; }}
/* the buttons under a figure: equal width, each label on one line */
[class*="st-key-actions_"] button {{ white-space: nowrap; }}
[class*="st-key-actions_"] button p {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.st-key-pillrow_rs {{ gap: .6rem; flex-wrap: wrap; }}
/* no "Ctrl+Enter to apply" hint: generating starts only with the button */
[data-testid="InputInstructions"] {{ display: none; }}
/* the generate button */
.st-key-genbtn button, .st-key-modgen button {{ min-width: 12rem; font-size: 1.05rem; font-weight: 700; }}
/* a modification request in the thread */
.mi-request {{ background: #F6F6F6; border-left: 4px solid {RED}; border-radius: 6px; padding: .5rem .8rem;
              margin: 1rem 0 .4rem 0; }}
.mi-cost {{ text-align: right; color: #555; font-size: .9rem; padding-top: .45rem; }}
/* sidebar: the library button stays at the bottom */
.st-key-history {{ height: calc(100vh - 18.5rem); overflow-y: auto; padding-right: .2rem; }}
.st-key-libbar {{ background: inherit; padding: .6rem 0 .2rem 0; border-top: 1px solid #E2E2E2; margin-top: .4rem; }}
.st-key-history button {{ text-align: left; justify-content: flex-start; font-weight: 400; }}

/* phones: header and category selector stay on one line instead of stacking */
@media (max-width: 640px) {{
  [data-testid="stMainBlockContainer"], .block-container {{ padding-top: 3.2rem !important;
      padding-left: .8rem !important; padding-right: .8rem !important; }}
  .st-key-topband [data-testid="stHorizontalBlock"] {{ flex-wrap: nowrap !important; gap: .4rem !important;
      align-items: center !important; }}
  .st-key-topband [data-testid="stColumn"] {{ min-width: 0 !important; width: auto !important; flex: 1 1 auto !important; }}
  .st-key-topband > div > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {{ display: none !important; }}
  .st-key-topband [data-testid="stColumn"]:last-child {{ flex: 0 0 auto !important; }}
  .mi-title {{ font-size: 1.3rem !important; text-align: left; }}
  .mi-credit .num {{ font-size: 1.05rem; }}
  .mi-credit .lbl {{ font-size: .62rem; }}
  .st-key-catbar {{ border-radius: 1.4rem; padding: 4px; }}
  .st-key-catbar [data-testid="stHorizontalBlock"] {{ flex-wrap: nowrap !important; overflow-x: auto;
      scrollbar-width: none; gap: .15rem !important; }}
  .st-key-catbar [data-testid="stHorizontalBlock"]::-webkit-scrollbar {{ display: none; }}
  .st-key-catbar [data-testid="stColumn"] {{ min-width: 0 !important; width: auto !important; flex: 0 0 auto !important; }}
  .st-key-catbar button {{ min-height: 2.1rem; padding: .25rem .7rem !important; font-size: .82rem; white-space: nowrap; }}
  .mi-subfields {{ font-size: .85rem; }}
  .st-key-pillrow, .st-key-pillrow_rs {{ flex-direction: column !important; align-items: stretch !important;
      gap: .45rem !important; }}
  .st-key-bgbar, .st-key-colbar {{ width: 100% !important; }}
  .st-key-bgbar > div, .st-key-colbar > div {{ flex: 1 1 0 !important; min-width: 0 !important; }}
  .st-key-bgbar button, .st-key-colbar button {{ width: 100% !important; min-height: 2.1rem; font-size: .82rem;
      padding: .2rem .5rem !important; }}
  .st-key-genbtn, .st-key-rsbtn {{ justify-content: stretch !important; }}
  .st-key-genbtn button, .st-key-rsbtn button {{ width: 100% !important; }}
}}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

DECO_SVG = f"""<div class="mi-deco"><svg width="190" height="58" viewBox="0 0 190 58" fill="none"
 stroke="{RED}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
 <path d="M6 50 L30 10 L52 50 Z"/><path d="M30 10 L30 50" stroke-dasharray="3 3"/>
 <circle cx="80" cy="30" r="18"/><path d="M62 30 Q80 38 98 30" stroke-dasharray="3 3"/><path d="M62 30 Q80 22 98 30"/>
 <path d="M112 50 L112 8 M108 46 L150 46"/><path d="M116 12 Q131 74 146 12"/>
 <path d="M158 22 L176 22 L176 46 L158 46 Z"/><path d="M158 22 L166 14 L184 14 L176 22 M184 14 L184 38 L176 46"/>
 <path d="M158 46 L166 38 L184 38 M166 38 L166 14" stroke-dasharray="3 3"/></svg></div>"""


# ---------------------------------------------------------------- settings, access, user
def setting(key):
    if os.environ.get(key):
        return os.environ[key]
    try:
        return st.secrets[key]
    except Exception:            # no secrets file
        return None


def current_user():
    """Whose figures the history shows: this browser (the id in its login token); locally, without a
    password, everything belongs to one user."""
    if st.session_state.get("user"):
        return st.session_state["user"]
    return "helyi" if not setting("APP_PASSWORD") else None


def _sign(browser_id, pw):
    import hashlib
    import hmac
    return hmac.new(pw.encode(), f"matekos-illusztrator:{browser_id}".encode(), hashlib.sha256).hexdigest()[:24]


def token_ok(pw):
    """A refresh keeps you logged in: the page's address carries a token signed with the password.
    Changing the password invalidates every token."""
    tok = st.query_params.get("t", "")
    if "." not in tok:
        return False
    bid, sig = tok.split(".", 1)
    import hmac
    if bid and hmac.compare_digest(sig, _sign(bid, pw)):
        st.session_state.update(authed=True, user=f"b-{bid}")
        return True
    return False


@st.cache_resource
def _failed_logins():
    return []                                 # shared by all sessions: times of wrong passwords


def login_ok():
    pw = setting("APP_PASSWORD")
    if not pw or st.session_state.get("authed") or token_ok(pw):
        return True
    import time as _time
    fails = _failed_logins()
    now = _time.time()
    fails[:] = [t for t in fails if now - t < 600]
    if len(fails) >= 8:                       # 8 wrong passwords in 10 minutes: logins pause
        st.markdown('<div class="mi-title">Matekos Illusztrátor</div>', unsafe_allow_html=True)
        st.error("Túl sok sikertelen belépési kísérlet. Próbáld újra néhány perc múlva.")
        return False
    st.markdown('<div class="mi-title">Matekos Illusztrátor</div>', unsafe_allow_html=True)
    with st.form("login"):
        entered = st.text_input("Jelszó", type="password", key="pw")
        ok = st.form_submit_button("Belépés", type="primary")
    if ok:
        import hmac
        if hmac.compare_digest(entered.encode(), pw.encode()):
            # keep this browser's id if it had one (its history stays), sign it with the current password
            old = st.query_params.get("t", "")
            bid = old.split(".", 1)[0] if "." in old and old.split(".", 1)[0].isalnum() else uuid.uuid4().hex[:16]
            st.query_params["t"] = f"{bid}.{_sign(bid, pw)}"
            st.session_state.update(authed=True, user=f"b-{bid}")
            st.rerun()
        fails.append(now)
        st.error("Hibás jelszó.")
    return False


def style_for(background, colors="color"):
    """The house style, with a white or a transparent background, in colour or in grayscale."""
    from engine import load_style
    s = load_style()
    s["canvas"]["transparent"] = background == "transparent"
    s["canvas"]["grayscale"] = colors == "gray"
    return s


def make_client():
    """The real Claude client; or, for tests and demos, a stand-in replaying stored replies
    (MATH_ILLUSTRATOR_FAKE_SPEC, MATH_ILLUSTRATOR_FAKE_EDIT), so the page can be tried without cost."""
    fake = os.environ.get("MATH_ILLUSTRATOR_FAKE_SPEC")
    if not fake:
        return None
    with open(fake, encoding="utf-8") as f:
        text = f.read()

    class Fake:
        def __init__(self):
            self.messages = self

        def create(self, **kw):
            reply = text
            if "You modify an existing" in kw["system"][0]["text"]:
                edit = os.environ.get("MATH_ILLUSTRATOR_FAKE_EDIT")
                reply = open(edit, encoding="utf-8").read() if edit else '{"edits": []}'
            usage = SimpleNamespace(input_tokens=300, output_tokens=400 if reply is not text else 4000,
                                    cache_creation_input_tokens=0, cache_read_input_tokens=6000)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=reply)], usage=usage,
                                   stop_reason="end_turn")
    return Fake()


# ---------------------------------------------------------------- stored figures
def get_store():
    if "store" not in st.session_state:
        st.session_state["store"] = _store.get_store(setting)
    return st.session_state["store"]


@st.cache_resource
def _store_version():
    return {"n": 0}                           # bumped after every save: the cached listing is refreshed


@st.cache_data(ttl=120, show_spinner=False)
def _all_rows(version, remote):
    """All index rows in one request, shared by every part of the page and every visitor for two
    minutes, or until the next save."""
    return _store.get_store(setting).list(limit=5000)


def store_rows(user=None, limit=500):
    """Index rows of the stored figures; if the remote store is unreachable, the local copies,
    with a notice (a free Supabase project pauses after a week without use)."""
    try:
        rows = _all_rows(_store_version()["n"], get_store().remote)
    except _store.StoreUnavailable as e:
        st.session_state["store_problem"] = str(e)
        rows = _store.LocalStore().list(limit=5000)
    if user is not None:
        rows = [r for r in rows if r.get("user_name") == user]
    rows = rows[:limit]
    meta = st.session_state.setdefault("meta", {})
    for r in rows:
        meta[r["folder"]] = r
    return rows


def runs(user=None):
    return [r["folder"] for r in store_rows(user)]


def save_folder(folder):
    _store_version()["n"] += 1                # the next listing shows this figure
    try:
        get_store().save(folder)
    except _store.StoreUnavailable as e:
        st.warning("Az ábra elkészült, de a közös tárolóba most nem sikerült menteni; ebben a munkamenetben "
                   f"elérhető, újraindítás után elveszhet. ({e})")


def ensure_local(folder):
    try:
        get_store().ensure_local(folder)
    except _store.StoreUnavailable as e:
        st.session_state["store_problem"] = str(e)


def read(folder, fname, as_json=False):
    path = os.path.join(RESULTS, folder, fname)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f) if as_json else f.read()


def md_money(text):
    """A price in formatted (Markdown) text: the dollar sign escaped, so two prices never become a formula."""
    return text.replace("$", "\\$")


def plain_math(text):
    """A task's formulas as plain text, for short titles: $12\\text{ cm}$ -> 12 cm, 35^\\circ -> 35°."""
    import re as _re
    s = _re.sub(r"\^\s*\{?\\circ\}?", "°", text)
    s = _re.sub(r"\\(?:text|mathrm|mathit|textrm|operatorname)\s*\{([^{}]*)\}", r"\1", s)
    s = _re.sub(r"\\(?:cdot|times)", "·", s)
    s = _re.sub(r"\\(?:,|;|:|!|quad|qquad)", " ", s)
    s = _re.sub(r"\\([A-Za-z]+)", r"\1", s)
    s = s.replace("$", "").replace("{", "").replace("}", "")
    return " ".join(s.split())


def task_markdown(text):
    """A task for display: its formulas rendered, its line breaks kept."""
    return "  \n".join((text or "").strip().splitlines())


def title_of(folder, n=60):
    row = st.session_state.get("meta", {}).get(folder)
    task = row["title"] if row and not read(folder, "task.txt") else (read(folder, "task.txt") or "").strip().replace("\n", " ")
    task = plain_math(re.sub(r"\s+", " ", task))          # titles are plain text: formulas without markup
    return (task[:n] + "…") if len(task) > n else (task or folder)


def when_of(folder):
    try:
        return datetime.datetime.strptime(folder[:15], "%Y%m%d-%H%M%S").strftime("%Y.%m.%d. %H:%M")
    except ValueError:
        return ""


def field_of(folder):
    row = st.session_state.get("meta", {}).get(folder)
    f = (read(folder, "mode.txt") or (row or {}).get("mode") or "geometry").strip()
    return "geometry" if f == "2d" else f


def money(v):
    return f"${v:,.2f}".replace(",", " ").replace(".", ",")


def money4(v):
    return f"${v:.4f}".replace(".", ",")


def friendly(line):
    m = re.search(r"attempt (\d+): asking", line)
    if m:
        return f"{m.group(1)}. próbálkozás: a modell megoldja a feladatot és megtervezi az ábrát…"
    if "temporarily unavailable" in line:
        return "A szolgáltatás most túlterhelt, rövid várakozás után újrapróbálom…"
    if re.search(r"\]\s+OK", line):
        return "Ellenőrzés: a megoldás és az ábra egyezik."
    if "FAILED" in line:
        return "Az ellenőrzés hibát talált, a modell javítja…"
    if "layout warning" in line:
        return "Az ábra helyes, de zsúfolt; a modell rendezi…"
    return None


# ---------------------------------------------------------------- credits
@st.cache_data(ttl=600, show_spinner=False)
def credit_status(n_runs, remote_spent=None):
    """Recomputed when the number of stored runs changes (after a figure), at most every 10 minutes
    otherwise; n_runs is only the cache key."""
    return balance(load_config(), admin_key=setting("ANTHROPIC_ADMIN_KEY"), spent_override=remote_spent)


def average_cost():
    costs = []
    for path in glob.glob(os.path.join(RESULTS, "*", f"{NAME}.run.json")):
        if os.path.exists(os.path.join(os.path.dirname(path), "demo.txt")):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                c = float(json.load(f).get("cost_usd", 0))
            if c > 0:
                costs.append(c)
        except (OSError, ValueError):
            pass
    return sum(costs) / len(costs) if costs else None


# ---------------------------------------------------------------- header and category selector
def header():
    with st.container(key="topband"):
        left, mid, right = st.columns([1.2, 2, 1.2], vertical_alignment="center")
        with left:
            st.markdown(DECO_SVG, unsafe_allow_html=True)
        with mid:
            st.markdown('<div class="mi-title">Matekos Illusztrátor</div>', unsafe_allow_html=True)
        with right:
            rows = store_rows(limit=5000)
            cfg = load_config()
            remote_spent = (_store.spent(rows, since=(cfg.get("credit") or {}).get("since"))
                            if get_store().remote else None)
            info = credit_status(len(rows), remote_spent)
            num_col, help_col = st.columns([4, 1], vertical_alignment="center")
            with num_col:
                value = money(info["balance"]) if info else "–"
                st.markdown(f'<div class="mi-credit"><div class="num">{value}</div>'
                            f'<div class="lbl">elérhető kreditek</div></div>', unsafe_allow_html=True)
            with help_col:
                with st.popover("?", help="Mit jelent ez a szám?"):
                    # a fixed, stated cost per figure (config: figure_cost_usd), not recomputed on every load
                    per_figure = float(load_config().get("figure_cost_usd", 0.06))
                    since = info["since"] if info else "–"
                    st.markdown(
                        "**Ez a teljes szervezet számára elérhető kreditösszeg.**\n\n"
                        f"Utolsó kreditfeltöltés: **{since.replace('-', '.')}.**\n\n"
                        f"Egy ábra elkészítése átlagosan kb. **{md_money(money(per_figure))}**; "
                        "egy módosítás ennél jóval kevesebb.\n\n"
                        "A pontos egyenleg a Claude Console Billing oldalán látható.")


@st.fragment
def category_bar():
    """Its own fragment: switching categories reruns only the selector and its description. Choosing
    a category while an earlier figure is open starts a new one (the whole page then reruns)."""
    if "mode" not in st.session_state:
        st.session_state["mode"] = "geometry"

    def choose(f):
        st.session_state["mode"] = f
        if st.session_state.get("view"):
            st.session_state.update(view=None, _full_rerun=True)
    with st.container(key="catbar"):
        cols = st.columns(len(FIELD_ORDER))
        for col, f in zip(cols, FIELD_ORDER):
            with col:
                st.button(FIELDS[f], key=f"cat_{f}", icon=FIELD_ICON[f], width="stretch",
                          type="primary" if st.session_state["mode"] == f else "secondary",
                          on_click=choose, args=(f,))
    mode = st.session_state["mode"]
    st.markdown(f'<div class="mi-subfields">{FIELD_HELP[mode][0].upper() + FIELD_HELP[mode][1:]}</div>',
                unsafe_allow_html=True)
    if st.session_state.pop("_full_rerun", False):
        st.rerun()


# ---------------------------------------------------------------- limits that protect the credits
def within_limits(kind="figure"):
    """A daily spending cap for the whole app and a daily figure limit per person (config: limits)."""
    lim = load_config().get("limits") or {}
    rows = store_rows(limit=5000)
    today = datetime.date.today().isoformat()
    spent_today = _store.spent(rows, since=today)
    if lim.get("daily_budget_usd") and spent_today >= float(lim["daily_budget_usd"]):
        st.error(f"Az alkalmazás mai keretét ({md_money(money(float(lim['daily_budget_usd'])))}) már elhasználtuk; "
                 "holnap újra lehet ábrát készíteni.")
        return False
    if kind == "figure" and lim.get("daily_figures_per_user"):
        if _store.figures_today(rows, current_user() or "helyi") >= int(lim["daily_figures_per_user"]):
            st.error(f"Ma már elkészítettél {lim['daily_figures_per_user']} ábrát, ez a napi keret; "
                     "holnap újra próbálkozhatsz.")
            return False
    return True


# ---------------------------------------------------------------- making a figure
def storage_settings():
    s = load_config().get("storage") or {}
    return float(s.get("quota_bytes", 1e9)), float(s.get("cleanup_at", 0.9)), float(s.get("cleanup_to", 0.8))


def ensure_sizes(rows):
    """Figures saved before sizes were recorded: measure them (and remove their failed attempts' images from
    the store), once per session. Returns True if anything was measured."""
    if not get_store().remote or st.session_state.get("sizes_done"):
        return False
    st.session_state["sizes_done"] = True
    todo = [r["folder"] for r in rows if r.get("bytes") is None]
    if not todo:
        return False
    from concurrent.futures import ThreadPoolExecutor

    def one(folder):
        try:
            return _store.measure_and_slim(get_store(), folder)
        except _store.StoreUnavailable:
            return None
    with st.spinner(f"A tárhely felmérése ({len(todo)} korábbi ábra)…"):
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(one, todo))
    _store_version()["n"] += 1
    return True


def storage_guard(keep):
    """Above 90% of the storage quota, the oldest conversations are deleted until usage is below 80%
    (benchmark figures and the figure just made are kept)."""
    if not get_store().remote:
        return
    rows = store_rows(limit=100000)
    if ensure_sizes(rows):
        rows = store_rows(limit=100000)
    quota, at, to = storage_settings()
    try:
        gone = _store.cleanup(get_store(), rows, quota, at, to, keep={keep})
    except _store.StoreUnavailable:
        return
    if gone:
        _store_version()["n"] += 1
        st.toast(f"Tárhely: {len(gone)} legrégebbi beszélgetés törölve, hogy legyen hely az újaknak.")


def make_figure(task, own, mode, folder, bg, colors, log=lambda m: None, extra=None):
    """One figure into its folder (task, settings, run), saved to the store. extra: more files to write
    first, e.g. the benchmark tag. Returns the pipeline's result."""
    out = os.path.join(RESULTS, folder)
    os.makedirs(out, exist_ok=True)
    files = {"task.txt": task.strip(), "mode.txt": mode, "user.txt": current_user() or "helyi",
             "background.txt": bg, "colors.txt": colors}
    if own and own.strip():
        files["solution.txt"] = own.strip()
    if os.environ.get("MATH_ILLUSTRATOR_FAKE_SPEC"):
        files["demo.txt"] = "demo run, not counted in the balance"
    for fname, content in files.items():
        with open(os.path.join(out, fname), "w", encoding="utf-8") as f:
            f.write(content + "\n")
    for fname, data in (extra or {}).items():
        with open(os.path.join(out, fname), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    res = illustrate_task(task, out, name=NAME, config=load_config(), client=make_client(), log=log,
                          style=style_for(bg, colors), solution_text=own or "", mode=mode)
    if res.wrong_field:                       # remembered for the "run it in the right category" button
        path = os.path.join(out, f"{NAME}.run.json")
        with open(path, encoding="utf-8") as f:
            run = json.load(f)
        run["wrong_field"] = res.wrong_field
        with open(path, "w", encoding="utf-8") as f:
            json.dump(run, f, ensure_ascii=False, indent=2)
    save_folder(folder)
    storage_guard(keep=folder)
    return res


def run_task(task, own, mode, folder=None):
    """Make a figure in the given category; folder=None starts a new entry in the history."""
    if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("MATH_ILLUSTRATOR_FAKE_SPEC"):
        st.error("Nincs beállítva az ANTHROPIC_API_KEY (lásd SETUP.md).")
        st.stop()
    if not within_limits("figure"):
        return
    # time plus a short random code: two users clicking in the same second get separate folders
    folder = folder or (datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4])
    with st.status("Az ábra készül… (általában fél–két perc)", expanded=True) as status:
        def log(line):
            text = friendly(line)
            if text:
                status.write(text)
        res = make_figure(task, own, mode, folder, st.session_state.get("bg", "white"),
                          st.session_state.get("colors", "color"), log)
        status.update(label="Kész az ábra." if res.ok else "Nem készült ábra.",
                      state="complete" if res.ok else "error", expanded=False)
    st.session_state["view"] = folder
    st.session_state["page"] = "main"
    st.rerun()


def run_edit(folder, request):
    """A modification: cheap (the model edits the finished figure), every success a new version."""
    if not within_limits("edit"):
        return
    out = os.path.join(RESULTS, folder)
    spec = read(folder, f"{NAME}.spec.json", as_json=True)
    log_ = read(folder, "edits.json", as_json=True) or []
    version = len(log_) + 2                                  # the original figure is version 1
    keep = os.path.join(out, "versions", f"v{version - 1}")  # the current figure, kept as it is
    os.makedirs(keep, exist_ok=True)
    for ext in (".png", ".svg", ".spec.json", ".report.json"):
        src = os.path.join(out, NAME + ext)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(keep, NAME + ext))
    with st.status("A módosítás készül…", expanded=False) as status:
        field = field_of(folder)
        res = edit_figure(spec, request, out, name=NAME, config=load_config(), client=make_client(),
                          style=style_for((read(folder, "background.txt") or "white").strip(),
                                          (read(folder, "colors.txt") or "color").strip()),
                          log=lambda m: None, field=field if field in FIELDS else "2d")
        status.update(label="Kész." if res.ok else "Nem sikerült.", state="complete" if res.ok else "error")
    with open(os.path.join(out, f"edit{version}.run.json"), "w", encoding="utf-8") as f:   # counted in the balance
        json.dump({"cost_usd": res.cost_usd, "request": request, "ok": res.ok, "attempts": res.attempts,
                   "message": res.message}, f, ensure_ascii=False, indent=2)
    if res.ok:
        log_.append({"version": version, "request": request.strip(), "cost_usd": res.cost_usd,
                     "time": datetime.datetime.now().isoformat(timespec="seconds")})
        with open(os.path.join(out, "edits.json"), "w", encoding="utf-8") as f:
            json.dump(log_, f, ensure_ascii=False, indent=2)
        st.session_state[f"modopen_{folder}"] = False
        save_folder(folder)
        st.rerun()
    shutil.rmtree(keep, ignore_errors=True)
    save_folder(folder)                                      # the failed attempt's cost is kept too
    msg = res.message[len("no change: "):] if res.message.startswith("no change: ") else res.message
    st.warning("A módosítás nem készült el, az ábra változatlan. " + msg)


# ---------------------------------------------------------------- when no figure was made
def folder_zip(folder):
    """The run's folder as a zip in memory: everything needed to find out what went wrong."""
    import io
    import zipfile
    buf = io.BytesIO()
    root = os.path.join(RESULTS, folder)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, files in os.walk(root):
            for fn in files:
                path = os.path.join(base, fn)
                z.write(path, os.path.join(folder, os.path.relpath(path, root)))
    return buf.getvalue()


def failure_details(folder, run):
    """What each attempt got wrong, in the program's words, and the whole run as a zip for a report."""
    attempts = run.get("attempts", [])
    with st.expander("Mi volt a hiba?", expanded=False):
        if not attempts:
            st.write(run.get("message", "") or "Nincs részletes napló.")
        for a_ in attempts:
            probs = a_.get("problems", []) + a_.get("layout_warnings", [])
            st.markdown(f"**{a_.get('attempt', '?')}. próbálkozás** ({a_.get('model', '')}, "
                        f"{'kész' if not probs else str(len(probs)) + ' probléma'})")
            for p in probs[:8]:
                st.markdown(f"- `{p[:300]}`")
            if len(probs) > 8:
                st.caption(f"… és még {len(probs) - 8}")
        st.download_button("Hibajelentés letöltése", folder_zip(folder), file_name=f"hibajelentes_{folder}.zip",
                           mime="application/zip", icon=":material/bug_report:", key=f"bug_{folder}")
        st.caption("A zip a futás teljes naplóját tartalmazza (feladat, a modell válaszai, az ellenőrzés eredménye); "
                   "ezt érdemes továbbítani, ha egy feladatnál nem készül ábra.")


# ---------------------------------------------------------------- pill selectors (background, colour mode)
BACKGROUNDS = {"white": ("Fehér háttér", ":material/crop_square:"),
               "transparent": ("Átlátszó háttér", ":material/texture:")}


COLOR_MODES = {"color": ("Színes", ":material/palette:"),
               "gray": ("Fekete-fehér", ":material/contrast:")}


def choose_bg(b):
    st.session_state["bg"] = b
    st.query_params["bg"] = b             # kept in the address: survives a reconnect or a refresh


def choose_colors(c):
    st.session_state["colors"] = c
    st.query_params["szin"] = c


def pill(key, options, current, on_click, prefix):
    """A compact pill selector: buttons side by side in a horizontal container (no columns: those
    shrank below their content and overlapped in narrow windows). The chosen option is a primary button,
    which the theme draws red with white text."""
    with st.container(key=key, horizontal=True, gap="small", width="content", wrap=False):
        for k, (label, icon) in options.items():
            st.button(label, key=f"{prefix}_{k}", icon=icon, on_click=on_click, args=(k,),
                      type="primary" if current == k else "secondary")



# ---------------------------------------------------------------- scoring (benchmark)
SCORE_CRITERIA = [
    ("complete", "Teljesség: minden szükséges elem megvan"),
    ("nothing_extra", "Nincs fölösleges elem"),
    ("colors", "Színezés (kiemelések, kitöltés)"),
    ("labels", "Feliratok elhelyezése"),
    ("marks", "Szögívek, jelölések"),
]
SCORE_LEVELS = {0: "Rossz", 1: "Elfogadható", 2: "Jó"}


@st.fragment
def score_panel(folder, compact=False):
    """Five criteria, each Rossz / Elfogadható / Jó (0-2 points), and a comment; saved with the figure
    and in the index, so a benchmark run can be summed up."""
    saved = read(folder, "score.json", as_json=True) or {}
    crit = saved.get("criteria", {})
    head = "Értékelés" + (f" · {saved['total']}/{saved['max']} pont" if saved.get("total") is not None else "")
    # an expandable panel like the own-solution bar: open by default, and it remembers if it was closed
    with st.expander(head, expanded=True, key=f"scoreexp_{folder}", icon=":material/grading:"):
        values = {}
        for key, label in SCORE_CRITERIA:
            values[key] = st.segmented_control(label, list(SCORE_LEVELS), format_func=SCORE_LEVELS.get,
                                               default=crit.get(key), key=f"sc_{key}_{folder}")
        comment = st.text_input("Megjegyzés (nem kötelező)", value=saved.get("comment", ""), key=f"sccom_{folder}")
        if st.button("Értékelés mentése", key=f"scsave_{folder}", type="primary", icon=":material/check:"):
            if any(v is None for v in values.values()):
                st.warning("Értékeld mind az öt szempontot.")
            else:
                data = {"criteria": values, "total": sum(values.values()), "max": 2 * len(values),
                        "comment": comment.strip(), "time": datetime.datetime.now().isoformat(timespec="seconds")}
                with open(os.path.join(RESULTS, folder, "score.json"), "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                save_folder(folder)
                st.session_state[f"scored_{folder}"] = f"Elmentve: {data['total']}/{data['max']} pont."
                st.rerun()                        # the summary and the history show the new score at once
        msg = st.session_state.pop(f"scored_{folder}", None)
        if msg:
            st.success(msg)


# ---------------------------------------------------------------- the result thread
@st.dialog("Teljes képernyő", width="large")
def full_screen(png, svg, stem):
    # the whole figure at once, also a tall one on a laptop: at most the visible screen height
    import base64
    with open(png, "rb") as f:
        data = base64.b64encode(f.read()).decode("ascii")
    st.markdown(f'<img src="data:image/png;base64,{data}" alt="ábra" style="display:block; margin:0 auto; '
                'max-width:100%; max-height:72vh; width:auto; height:auto; object-fit:contain;">',
                unsafe_allow_html=True)
    if svg and os.path.exists(svg):
        with open(svg, "rb") as f:
            st.download_button("Letöltés SVG-ként (nyomtatáshoz)", f, file_name=f"{stem}.svg", mime="image/svg+xml",
                               icon=":material/download:", type="primary")


def actions(folder, k, png, svg, cost_text, last):
    stem = f"abra_{folder}_v{k}"
    # four equal buttons (the longest label decides their width), the credits on the right
    with st.container(key=f"actions_{folder}_{k}"):
        c1, c2, c3, c4, cost = st.columns([1, 1, 1, 1, 1.15], vertical_alignment="center")
        with c1:
            with open(png, "rb") as f:
                st.download_button("Letöltés", f, file_name=f"{stem}.png", mime="image/png", key=f"dl_{folder}_{k}",
                                   icon=":material/download:", type="primary", width="stretch")
        with c2:
            if st.button("Teljes képernyő", key=f"fs_{folder}_{k}", icon=":material/fullscreen:", type="primary",
                         width="stretch"):
                full_screen(png, svg, stem)
        with c3:
            if last and st.button("Kézi szerkesztés", key=f"restyle_{folder}", icon=":material/tune:",
                                  type="primary", width="stretch"):
                st.session_state[f"restyleopen_{folder}"] = True
                st.session_state[f"modopen_{folder}"] = False
                st.session_state[f"rs_bg_{folder}"] = (read(folder, "background.txt") or "white").strip()
        with c4:
            if last and st.button("Módosítás kérése", key=f"mod_{folder}", icon=":material/edit:", type="primary",
                                  width="stretch"):
                st.session_state[f"modopen_{folder}"] = True
                st.session_state[f"restyleopen_{folder}"] = False
        with cost:
            st.markdown(f'<div class="mi-cost">{cost_text}</div>', unsafe_allow_html=True)


def run_manual(folder, bg, colors, spec=None, changes=()):
    """A teacher's free edit: background, colour mode and the elements' display properties. The saved
    spec is drawn again (no model call, no credits); the result is a new version of the figure."""
    from engine import process_spec
    out = os.path.join(RESULTS, folder)
    old_bg = (read(folder, "background.txt") or "white").strip()
    old_col = (read(folder, "colors.txt") or "color").strip()
    spec = spec or read(folder, f"{NAME}.spec.json", as_json=True)
    log_ = read(folder, "edits.json", as_json=True) or []
    version = len(log_) + 2
    keep = os.path.join(out, "versions", f"v{version - 1}")
    os.makedirs(keep, exist_ok=True)
    for ext in (".png", ".svg", ".spec.json", ".report.json"):
        src = os.path.join(out, NAME + ext)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(keep, NAME + ext))
    report = process_spec(spec, style_for(bg, colors), os.path.join(out, NAME), human=True)
    if not report.get("rendered"):
        for ext in (".png", ".svg", ".spec.json", ".report.json"):   # the previous version stays the current one
            src = os.path.join(keep, NAME + ext)
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(out, NAME + ext))
        shutil.rmtree(keep, ignore_errors=True)
        st.warning("Az újrarajzolás nem sikerült, az ábra változatlan. " + (report.get("error") or ""))
        return
    with open(os.path.join(out, f"{NAME}.spec.json"), "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    for fn, val in (("background.txt", bg), ("colors.txt", colors)):
        with open(os.path.join(out, fn), "w", encoding="utf-8") as f:
            f.write(val + "\n")
    parts = []
    if bg != old_bg:                                      # the colours are listed per element below
        parts.append(BACKGROUNDS[bg][0])
    parts += list(changes)
    summary = "; ".join(parts) or "újrarajzolás"
    log_.append({"version": version, "kind": "manual", "cost_usd": 0.0,
                 "request": summary if len(summary) < 400 else summary[:397] + "…",
                 "time": datetime.datetime.now().isoformat(timespec="seconds")})
    with open(os.path.join(out, "edits.json"), "w", encoding="utf-8") as f:
        json.dump(log_, f, ensure_ascii=False, indent=2)
    st.session_state[f"restyleopen_{folder}"] = False
    save_folder(folder)
    st.rerun()


def gray_fills(folder, spec):
    """Which shapes the figure's black-and-white drawing actually fills (a lone shape that is simply the
    figure is not filled there): drawn once in grey to a scratch file."""
    import tempfile
    import render as _render
    from engine import process_spec
    with tempfile.TemporaryDirectory() as tmp:
        process_spec(spec, style_for((read(folder, "background.txt") or "white").strip(), "gray"),
                     os.path.join(tmp, "g"), human=True)
        return set(_render.LAST_FILLED)


@st.fragment
def restyle_panel(folder):
    """Kézi szerkesztés: background and colour mode, and the figure's elements in a table. Its own
    fragment: editing cells reruns only this panel."""
    import pandas as pd
    import editor
    st.caption("Kézi szerkesztés: háttér, színmód és az ábra elemei. Ingyenes, nem használ kreditet; "
               "a nagyobb változtatásokhoz ott a Módosítás gomb.")
    import hashlib
    bk = f"rs_bg_{folder}"
    st.session_state.setdefault(bk, "white")
    spec = read(folder, f"{NAME}.spec.json", as_json=True) or {"objects": []}
    gray = (read(folder, "colors.txt") or "color").strip() == "gray"
    # the rows belong to this exact description: after a Módosítás the table is built afresh
    sig = hashlib.sha1(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    rkey = f"ed_rows_{folder}_{sig}"
    if rkey not in st.session_state:
        has_axes = any(o.get("type") in ("axes", "graph") for o in spec.get("objects", []))
        st.session_state[rkey] = editor.rows(spec, gray_filled=gray_fills(folder, spec) if gray else None,
                                             dots=editor.dots_of(spec, style_for("white", "color")),
                                             axes=editor.axis_info(spec, style_for("white", "color")) if has_axes else None)
    st.session_state[f"ed_rkey_{folder}"] = rkey             # which table belongs to the figure now
    rows = st.session_state[rkey]
    if not rows:
        st.info("Ezen az ábrán nincs külön szerkeszthető elem; a háttér itt is cserélhető.")
    # three tables, so each offers only its own options: points, lines, areas
    sel = st.column_config.SelectboxColumn
    edited = {}
    has_edges = any(":edge:" in r["_k"] for r in rows)
    for kind, title, looks, colours, with_side in editor.TABLES:
        part = editor.split(rows)[kind]
        if not part:
            continue
        cols = (["Elem", "Felirat", "Szín"] if kind == "halmaz"
                else ["Elem", "Megjelenés", "Szín"] if kind == "határ"
                else editor.TABLE_COLUMNS + (["Felirat helye"] if with_side else []))
        looks = [x for x in (looks or []) if x != editor.BY_VISIBILITY or has_edges]
        df = pd.DataFrame(part, columns=["_k"] + cols).set_index("_k")[cols]
        st.markdown(f"**{title}**")
        config = {
            "Elem": st.column_config.TextColumn("Elem", width="small"),
            "Megjelenés": sel("Megjelenés", options=looks, format_func=editor.shown, help={
                "pont": "Pöttyel vagy pötty nélkül. A pont teljes elrejtéséhez: pötty nélkül, és töröld a feliratát.",
                "vonal": "Normál, szaggatott vagy vékony vonal; rejtett: nem látszik. Takarás szerint: a test "
                         "takarásban lévő élei szaggatottak.",
                "terület": "Kitöltéssel vagy anélkül. A terület teljes elrejtéséhez: kitöltés nélkül, töröld a "
                           "nevét, és rejtsd el az oldalait a Vonalak között."}.get(kind, "")),
            "Szín": sel("Szín", options=colours, format_func=editor.shown,
                        help="Az elem színe: a pötty, a vonal, illetve a kitöltés színe."),
            "Felirat": st.column_config.TextColumn("Felirat", help="Üresen hagyva nincs felirat. Görög betűk "
                                                   "írhatók közvetlenül (α, β, δ); „(érték)” a szög mért értéke."),
            "Felirat színe": sel("Felirat színe", options=editor.LABEL_COLOURS, format_func=editor.shown),
        }
        if kind == "határ":
            config = {"Elem": config["Elem"],
                      "Megjelenés": sel("Megjelenés", options=looks, format_func=editor.shown,
                                        help="Az értelmezési tartomány végén álló szaggatott függőleges vonal."),
                      "Szín": sel("Szín", options=colours, format_func=editor.shown)}
        if kind == "tengely":
            config["Megjelenés"] = sel("Jelölés", options=looks, format_func=editor.shown,
                                       help="A kiemelt szám jelölése a tengelyen (a rövid vonás).")
            config["Szín"] = sel("Jelölés színe", options=colours, format_func=editor.shown)
            config["Felirat"] = st.column_config.TextColumn("Felirat", help="A szám a tengely mellett; üresen "
                                                            "hagyva nem látszik.")
        if kind == "halmaz":
            config = {"Elem": config["Elem"],
                      "Felirat": st.column_config.TextColumn("Felirat", help="A halmazok neve, az alaphalmaz neve és "
                                                             "az ismeretlenek jele; üresen hagyva nem látszik."),
                      "Szín": sel("Szín", options=colours, format_func=editor.shown,
                                  help="A kiemelt (satírozott) halmaz kitöltésének színe.")}
        if with_side:
            config["Felirat helye"] = sel("Felirat helye", options=editor.SIDES,
                                          help="Egyenes vonalaknál: a felirat a vonal másik oldalára kerül.")
        out = st.data_editor(df, key=f"ed_{kind}_{folder}", hide_index=True, width="stretch", num_rows="fixed",
                             disabled=["Elem"], column_config=config)
        edited.update(out.to_dict("index"))
    st.caption("Az üres cellák az adott elemre nem vonatkoznak.")
    left, right = st.columns([3, 1.4], vertical_alignment="center")
    with left:
        with st.container(key="pillrow_rs", horizontal=True):
            pill("bgbar", BACKGROUNDS, st.session_state[bk], lambda b: st.session_state.__setitem__(bk, b),
                 f"rsbg_{folder}")
    with right:
        with st.container(key="rsbtn"):
            if st.button("Csere (free)", key=f"rsgo_{folder}", type="primary", icon=":material/refresh:",
                         width="stretch"):
                after = editor.merge(rows, edited)
                # a black-and-white figure becomes an ordinary one with what the table shows (black, grey)
                new_spec, changes = editor.apply(spec, rows, after, explicit=gray)
                run_manual(folder, st.session_state[bk], "color", new_spec, changes)


def show_thread(folder):
    ensure_local(folder)
    run = read(folder, f"{NAME}.run.json", as_json=True) or {}
    spec = read(folder, f"{NAME}.spec.json", as_json=True)
    log_ = read(folder, "edits.json", as_json=True) or []
    out = os.path.join(RESULTS, folder)

    import html as _html
    with st.container(key="taskcard"):
        st.markdown(task_markdown(read(folder, "task.txt")))
    given = read(folder, "solution.txt")
    if given:
        with st.expander("Megadott megoldás (az ábra ennek jelöléseit és menetét követi)"):
            st.write(given)
    if spec and spec.get("remarks"):
        st.warning("Eltérés a megadott megoldástól: " + spec["remarks"])

    if not os.path.exists(os.path.join(out, f"{NAME}.png")):
        msg = run.get("message", "")
        other = run.get("wrong_field")
        if other in FIELDS:
            st.info(f"Ez a feladat inkább a(z) **{FIELDS[other]}** kategóriába tartozik, ezért itt nem készült ábra.")
            if st.button(f"Futtatás a(z) {FIELDS[other]} kategóriában", key=f"rerun_{folder}", type="primary"):
                st.session_state["mode"] = other
                run_task(read(folder, "task.txt") or "", read(folder, "solution.txt") or "", other, folder)
            return
        if msg.startswith("no figure: ") and "unavailable" not in msg and "API error" not in msg and not other:
            st.warning("Ehhez a szöveghez nem készült ábra. Indoklás: " + msg[len("no figure: "):])
        elif "unavailable" in msg:
            st.warning("A szolgáltatás most túlterhelt volt, nem készült ábra. Próbáld újra néhány perc múlva.")
        elif msg.startswith("program error"):
            st.error("Programhiba miatt nem készült ábra: ez nem a feladat vagy a modell hibája. "
                     "Töltsd le a hibajelentést (lent), és küldd tovább; a feladat a hiba javítása után működni fog.")
        elif "API error" in msg:
            st.error("A modell elérése nem sikerült (" + msg + "). Ellenőrizd az API-kulcsot.")
        else:
            st.error("Három próbálkozás után sem készült ellenőrzött ábra; a feladat emberi átnézést igényel.")
        failure_details(folder, run)
        return

    n = len(log_) + 1
    total = 0.0
    for k in range(1, n + 1):
        kind = log_[k - 2].get("kind") if k > 1 else None
        restyle = kind in ("restyle", "manual")
        if k > 1:
            what = {"restyle": "Színmód/háttér csere", "manual": "Kézi szerkesztés"}.get(kind, "Módosítás")
            st.markdown(f'<div class="mi-request"><b>{what}:</b> {log_[k - 2]["request"]}</div>',
                        unsafe_allow_html=True)
        base = os.path.join(out, "versions", f"v{k}") if k < n else out
        png, svg = os.path.join(base, f"{NAME}.png"), os.path.join(base, f"{NAME}.svg")
        cost_k = float(run.get("cost_usd", 0)) if k == 1 else float(log_[k - 2].get("cost_usd", 0))
        total += cost_k
        st.image(png, width="stretch")
        text = (f"Felhasznált kredit: <b>{money4(cost_k)}</b>" if k == 1 else
                f"Szerkesztés: ingyenes · összesen: <b>{money4(total)}</b>" if restyle else
                f"Ez a módosítás: {money4(cost_k)} · összesen: <b>{money4(total)}</b>")
        actions(folder, k, png, svg, text, last=(k == n))
        if k == 1:
            score_panel(folder)

    if st.session_state.get(f"restyleopen_{folder}"):
        restyle_panel(folder)
    if st.session_state.get(f"modopen_{folder}"):
        st.caption("Írd le, mit változtassak az ábrán (pl. színek, feliratok, segédvonalak). "
                   "Egy módosítás jóval kevesebb kreditbe kerül, mint egy új ábra.")
        req = st.text_area("Módosítás kérése", key=f"req_{folder}", height=90,
                           placeholder="Pl.: az AB szakasz legyen kék; ne legyen kitöltés; a C-nél lévő szög neve legyen γ")
        with st.container(key="modgen"):
            if st.button("Generál!", key=f"modgo_{folder}", type="primary") and req.strip():
                run_edit(folder, req)

    if spec and spec.get("solution"):
        label = "Megoldás (a megadott megoldás szerint)" if read(folder, "solution.txt") else "Megoldás"
        with st.expander(label, expanded=False):
            st.write(spec["solution"])
    with st.expander("Ellenőrzés"):
        report = read(folder, f"{NAME}.report.json", as_json=True) or {}
        for c in report.get("checks", []):
            chk = c["check"]
            what = chk.get("of", chk.get("point", chk.get("vertex", chk.get("graph", chk.get("solid", "")))))
            st.write(f"{'✅' if c['ok'] else '❌'} {chk['type']} {what}: várt {c['expected']}, az ábrán {c['actual']}")
        attempts = run.get("attempts", [])
        models = sorted({a.get("model", "") for a in attempts if a.get("model")})
        st.caption(f"Próbálkozások: {len(attempts)} · modell: {', '.join(models) or '–'} · idő: {run.get('seconds', 0)} s")


# ---------------------------------------------------------------- the library (all users)
# ---------------------------------------------------------------- benchmark
EXPORT_FILES = ("task.txt", "bench.json", f"{NAME}.spec.json", f"{NAME}.run.json", "score.json", f"{NAME}.png",
                f"versions/v1/{NAME}.png", "solution.txt")


def export_run(run, rows, tasks, progress=None):
    """A benchmark run as one zip, for analysing where the points are lost: per task the benchmark's own
    figure, its spec and run log, the task, and the score with the comment, plus scores.csv. Only these
    files, downloaded in parallel (all files one by one took minutes on the free server)."""
    import csv
    import io
    import zipfile
    from concurrent.futures import ThreadPoolExecutor
    mine = [r for r in rows if r.get("bench_run") == run]
    jobs = [(r["folder"], rel) for r in mine for rel in EXPORT_FILES
            if not (rel.startswith("versions/") and (r.get("versions") or 1) == 1)]
    store_ = get_store()

    def get(job):
        folder, rel = job
        try:
            store_.fetch(folder, rel, fresh=True)
        except _store.StoreUnavailable:
            pass                                  # e.g. no score.json for an unscored figure
        return job
    with ThreadPoolExecutor(max_workers=8) as pool:
        for i, _ in enumerate(pool.map(get, jobs), 1):
            if progress and (i % 8 == 0 or i == len(jobs)):
                progress(i / len(jobs))
    buf, table = io.BytesIO(), io.StringIO()
    w = csv.writer(table)
    w.writerow(["task", "category", "figure", "total"] + [k for k, _ in SCORE_CRITERIA] + ["comment", "cost_usd"])
    by_task = {t["id"]: t for t in tasks}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r in mine:
            folder, tid = r["folder"], r.get("bench_task") or r["folder"]
            root = os.path.join(RESULTS, folder)
            later = (r.get("versions") or 1) > 1
            for rel in EXPORT_FILES:
                path = os.path.join(root, rel)
                if not os.path.exists(path) or (rel == f"{NAME}.png" and later):
                    continue                      # the benchmark's own figure: version 1 if modified later
                z.write(path, os.path.join(tid, f"{NAME}.png" if rel.startswith("versions/") else rel))
            sc = read(folder, "score.json", as_json=True) or {}
            crit = sc.get("criteria", {})
            w.writerow([tid, by_task.get(tid, {}).get("mode", r.get("mode", "")), "igen" if r.get("ok") else "nem",
                        sc.get("total", "")] + [crit.get(k, "") for k, _ in SCORE_CRITERIA]
                       + [sc.get("comment", ""), r.get("cost_usd", "")])
        z.writestr("scores.csv", "\ufeff" + table.getvalue())
    return buf.getvalue()



def bench_tasks():
    path = os.path.join(HERE, "benchmark", "tasks.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("tasks", [])


def bench_folder(run_name, task_id):
    import hashlib
    slug = re.sub(r"[^A-Za-z0-9]+", "-", run_name).strip("-").lower()[:40] or "futtatas"
    tag = hashlib.sha1(run_name.encode("utf-8")).hexdigest()[:6]     # different run names never share a folder
    return f"bench-{slug}-{tag}-{task_id}"


def bench_runs(rows):
    seen = []
    for r in rows:                                    # newest first
        if r.get("bench_run") and r["bench_run"] not in seen:
            seen.append(r["bench_run"])
    return seen


def figure_image(folder, row=None):
    """The figure the benchmark made: version 1, even if it was modified or redrawn later, downloaded
    fresh from the store (a local copy of the same name may belong to another figure)."""
    later = bool(row and (row.get("versions") or 1) > 1)
    rel = f"versions/v1/{NAME}.png" if later else f"{NAME}.png"
    done = st.session_state.setdefault("fresh_fetched", set())
    if folder not in done:                    # fresh once per session; then the copy just downloaded is used
        try:
            get_store().fetch(folder, rel, fresh=True)
            get_store().fetch(folder, "score.json", fresh=True)
            done.add(folder)
        except _store.StoreUnavailable:
            pass
    png = os.path.join(RESULTS, folder, rel)
    return png if os.path.exists(png) else None


def admin_ok():
    """The Benchmark page needs the admin password (ADMIN_PASSWORD). Remembered like the login: a token
    in the address, signed with the admin password (changing it locks everyone out again). Without any
    password set (local use) the page is open; online without ADMIN_PASSWORD it stays locked."""
    import hmac
    admin_pw = setting("ADMIN_PASSWORD")
    if not admin_pw:
        if not setting("APP_PASSWORD"):
            return True                                    # local use without passwords
        st.subheader("Benchmark")
        st.info("A Benchmark oldal admin jelszóval védett. Állítsd be az ADMIN_PASSWORD titkot az alkalmazás "
                "beállításaiban (Settings → Secrets).")
        return False
    if st.session_state.get("admin"):
        return True
    bid = (st.query_params.get("t", "").split(".", 1)[0]) or "helyi"
    sig = _sign("admin:" + bid, admin_pw)
    if hmac.compare_digest(st.query_params.get("adm", ""), sig):
        st.session_state["admin"] = True
        return True
    import time as _time
    fails = _failed_logins()
    now = _time.time()
    fails[:] = [t_ for t_ in fails if now - t_ < 600]
    st.subheader("Benchmark")
    if len(fails) >= 8:
        st.error("Túl sok sikertelen belépési kísérlet. Próbáld újra néhány perc múlva.")
        return False
    with st.form("admin_login"):
        entered = st.text_input("Admin jelszó", type="password", key="admin_pw")
        ok = st.form_submit_button("Belépés", type="primary")
    if ok:
        if hmac.compare_digest(entered.encode(), admin_pw.encode()):
            st.session_state["admin"] = True
            st.query_params["adm"] = sig
            st.rerun()
        fails.append(now)
        st.error("Hibás admin jelszó.")
    return False


def bench_page():
    top_l, top_r = st.columns([4, 1], vertical_alignment="center")
    with top_l:
        st.subheader("Benchmark: az ábrák minőségének mérése")
    with top_r:
        if st.button("Vissza", icon=":material/arrow_back:", width="stretch", key="bench_back"):
            st.session_state["page"] = "main"
            st.rerun()
    tasks = bench_tasks()
    rows = store_rows(limit=5000)
    if not st.session_state.get("bench_repaired"):     # once per session: rows saved before the columns existed
        st.session_state["bench_repaired"] = True
        try:
            n = _store.repair_rows(get_store(), rows)
        except _store.StoreUnavailable:
            n = 0
        if n:
            _store_version()["n"] += 1
            st.toast(f"{n} benchmark-ábra adatai helyreállítva a tárolt fájlokból.")
            rows = store_rows(limit=5000)
    runs_ = bench_runs(rows)
    t_run, t_review, t_sum = st.tabs(["Futtatás", "Értékelés", "Összesítés"])

    with t_run:
        st.write(f"A feladatsor **{len(tasks)}** feladatból áll (`benchmark/tasks.json`). Egy futtatás minden "
                 "feladathoz elkészíti az ábrát a jelenlegi beállításokkal; utána az Értékelés fülön pontozhatod.")
        name = st.text_input("A futtatás neve", value=datetime.datetime.now().strftime("futtatás %Y-%m-%d %H:%M"),
                             key="bench_name")
        avg = average_cost() or 0.10                       # no history yet: about 10 cents a figure
        st.caption(f"Becsült költség: kb. {md_money(money(avg * len(tasks)))} · egy ábra átlagosan {md_money(money(avg))}. "
                   "Ha a futtatás megszakad, ugyanezzel a névvel újraindítva a már elkészült feladatokat kihagyja.")
        if st.button("Benchmark indítása", type="primary", icon=":material/play_arrow:", key="bench_go"):
            bar = st.progress(0.0, text="Indul…")
            done = 0
            for i, t in enumerate(tasks, 1):
                folder = bench_folder(name, t["id"])
                if any(r.get("bench_run") == name and r.get("bench_task") == t["id"] for r in rows) or \
                        os.path.exists(os.path.join(RESULTS, folder, f"{NAME}.run.json")):
                    bar.progress(i / len(tasks), text=f"{i}/{len(tasks)}: {t['id']} (már kész, kihagyva)")
                    continue
                if not within_limits("figure"):
                    break
                bar.progress((i - 1) / len(tasks), text=f"{i}/{len(tasks)}: {t['id']} készül…")
                make_figure(t["task"], t.get("solution", ""), t.get("mode", "geometry"), folder, "white", "color",
                            extra={"bench.json": {"run": name, "task": t["id"]}})
                done += 1
            bar.progress(1.0, text=f"Kész: {done} új ábra.")
            st.success("A futtatás elkészült. Az Értékelés fülön pontozhatod az ábrákat.")

    with t_review:
        if not runs_:
            st.info("Még nincs benchmark-futtatás.")
        else:
            c1, c2 = st.columns(2)
            with c1:
                run = st.selectbox("Futtatás", runs_, key="bench_review_run")
            with c2:
                other = st.selectbox("Összehasonlítás ezzel (nem kötelező)", ["—"] + [r for r in runs_ if r != run],
                                     key="bench_compare_run")
            if st.button("Futtatás exportálása", icon=":material/download:", key="bench_export_prep"):
                bar = st.progress(0.0, text="Az export készül…")
                st.session_state["bench_export"] = (run, export_run(
                    run, rows, tasks, progress=lambda f: bar.progress(f, text=f"Az export készül… {round(100 * f)}%")))
                bar.empty()
            exp = st.session_state.get("bench_export")
            if exp and exp[0] == run:
                slug = re.sub(r"[^A-Za-z0-9]+", "-", run).strip("-").lower()
                st.download_button(f"Letöltés: {run}.zip", exp[1], file_name=f"benchmark-{slug}.zip",
                                   mime="application/zip", type="primary", icon=":material/folder_zip:",
                                   key="bench_export_dl")
                st.caption("A zip minden feladat ábráját, leírását (spec), futási naplóját, pontszámát és "
                           "megjegyzését tartalmazza, és egy scores.csv táblázatot. Ezt küldd el az elemzéshez.")
            by_key = {(r.get("bench_run"), r.get("bench_task")): r for r in rows}
            items = [(t, by_key[(run, t["id"])]) for t in tasks if (run, t["id"]) in by_key]
            if not items:
                st.info("Ebben a futtatásban nincs ábra a jelenlegi feladatsorból.")
                items = [(None, None)]                # nothing to show: the loop below skips it
            # one task at a time: light enough for a small server, and a natural order for scoring
            if st.session_state.get("bench_idx_run") != run:
                st.session_state.update(bench_idx=0, bench_idx_run=run)
            idx = min(st.session_state.get("bench_idx", 0), len(items) - 1)
            labels = [("✓ " if r and r.get("score") else "· ") + f"{i + 1}. {t['id'] if t else '—'}"
                      for i, (t, r) in enumerate(items)]
            n1, n2, n3 = st.columns([1, 3, 1], vertical_alignment="bottom")
            with n1:
                if st.button("Előző", icon=":material/chevron_left:", width="stretch", disabled=idx == 0,
                             key="bench_prev"):
                    st.session_state["bench_idx"] = idx - 1
                    st.rerun()
            with n2:
                pick = st.selectbox(f"Feladat ({sum(1 for _, r in items if r and r.get('score'))}/{len(items)} értékelve)",
                                    range(len(items)), index=idx, format_func=lambda i: labels[i], key=f"bench_pick_{idx}")
                if pick != idx:
                    st.session_state["bench_idx"] = pick
                    st.rerun()
            with n3:
                if st.button("Következő", icon=":material/chevron_right:", width="stretch",
                             disabled=idx >= len(items) - 1, key="bench_next"):
                    st.session_state["bench_idx"] = idx + 1
                    st.rerun()
            for t, row in items[idx:idx + 1]:
                if row is None:
                    continue
                folder = row["folder"]
                with st.container(border=True, key=f"bench_task_{folder}"):
                    st.markdown(f"**{t['id']}** · {FIELDS.get(t.get('mode', ''), '')}")
                    with st.expander("A feladat szövege"):
                        st.markdown(task_markdown(t["task"]))
                    if t.get("note"):
                        st.caption("Az ideális ábra: " + t["note"])
                    cols = st.columns(3 if other != "—" else 2)
                    with cols[0]:
                        st.caption(f"Ez a futtatás ({run})" + (
                            " · az eredeti ábra; később módosították" if (row.get("versions") or 1) > 1 else ""))
                        png = figure_image(folder, row)
                        if png:
                            st.image(png, width="stretch")
                        else:
                            st.warning("Nem készült ábra.")
                    k = 1
                    if other != "—":
                        orow = by_key.get((other, t["id"]))
                        with cols[1]:
                            st.caption(f"Összehasonlítás ({other})" + (
                                f" · {orow['score_total']}/10" if orow and orow.get("score_total") is not None else ""))
                            opng = figure_image(orow["folder"], orow) if orow else None
                            if opng:
                                st.image(opng, width="stretch")
                            else:
                                st.caption("Nincs ábra.")
                        k = 2
                    with cols[k]:
                        st.caption("Jóváhagyott minta")
                        ref = t.get("reference")
                        ref_png = os.path.join(HERE, "example_output",
                                               os.path.basename(ref).replace(".json", ".png")) if ref else None
                        if ref_png and os.path.exists(ref_png):
                            st.image(ref_png, width="stretch")
                        else:
                            st.caption("Nincs jóváhagyott minta.")
                    if png:
                        score_panel(folder)

    with t_sum:
        if not runs_:
            st.info("Még nincs benchmark-futtatás.")
        else:
            table = []
            for run in runs_:
                rr = [r for r in rows if r.get("bench_run") == run]
                scored = [r for r in rr if r.get("score")]
                line = {"Futtatás": run, "Feladat": len(rr), "Ábra készült": sum(1 for r in rr if r.get("ok")),
                        "Értékelt": len(scored)}
                for key, label in SCORE_CRITERIA:
                    vals = [r["score"]["criteria"].get(key) for r in scored if r["score"].get("criteria")]
                    vals = [v for v in vals if v is not None]
                    line[label.split(":")[0]] = round(sum(vals) / len(vals), 2) if vals else None
                tot = [r["score"]["total"] for r in scored]
                line["Összesen %"] = round(100 * sum(tot) / (10 * len(tot)), 1) if tot else None
                line["Költség"] = money(_store.spent(rr))
                table.append(line)
            st.dataframe(table, hide_index=True, width="stretch")
            st.caption("A szempontok átlaga 0 (rossz) és 2 (jó) között; az összesen az elérhető pontok százaléka. "
                       "Egy változtatás akkor javít, ha a következő futtatás összesítése magasabb.")
            with st.expander("Régi futtatások törlése", icon=":material/delete:"):
                def run_label(run):
                    rr = [r for r in rows if r.get("bench_run") == run]
                    when = min((str(r.get("created_at", ""))[:10] for r in rr), default="")
                    size = _store.usage(rr) / 1e6
                    return f"{run} · {len(rr)} ábra · {size:.1f} MB · {when}"
                chosen = st.multiselect("Törlendő futtatások", runs_, format_func=run_label, key="bench_del_pick")
                sure = st.checkbox("Igen, a kijelölt futtatások összes ábráját és pontszámát véglegesen törlöm.",
                                   key="bench_del_sure", disabled=not chosen)
                if st.button("Kijelöltek törlése", icon=":material/delete:", disabled=not (chosen and sure),
                             key="bench_del_go"):
                    folders = [r["folder"] for r in rows if r.get("bench_run") in chosen]
                    bar = st.progress(0.0, text="Törlés…")
                    for i, folder in enumerate(folders, 1):
                        try:
                            get_store().delete(folder)
                        except _store.StoreUnavailable:
                            pass
                        bar.progress(i / len(folders), text=f"Törlés… {i}/{len(folders)}")
                    _store_version()["n"] += 1
                    for k in ("bench_del_pick", "bench_del_sure", "bench_review_run", "bench_compare_run"):
                        st.session_state.pop(k, None)
                    st.toast(f"{len(chosen)} futtatás törölve ({len(folders)} ábra).")
                    st.rerun()


def usage_donut(frac, size=86):
    """A small donut: the used share of the storage, red when the guard is near."""
    import math
    r, c = 34, 2 * math.pi * 34
    used = max(0.0, min(frac, 1.0))
    colour = RED if used >= 0.85 else "#6B6B6B"
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 86 86" aria-label="tárhely">'
            f'<circle cx="43" cy="43" r="{r}" fill="none" stroke="#E6E6E6" stroke-width="12"/>'
            f'<circle cx="43" cy="43" r="{r}" fill="none" stroke="{colour}" stroke-width="12" '
            f'stroke-dasharray="{used * c:.1f} {c:.1f}" transform="rotate(-90 43 43)"/>'
            f'<text x="43" y="48" text-anchor="middle" font-size="16" font-weight="600" fill="#333">'
            f'{round(100 * used)}%</text></svg>')


def storage_panel():
    if not get_store().remote:
        return
    rows = store_rows(limit=100000)
    if ensure_sizes(rows):
        rows = store_rows(limit=100000)
    quota, at, to = storage_settings()
    used = _store.usage(rows)
    c1, c2 = st.columns([1, 6], vertical_alignment="center")
    with c1:
        st.markdown(usage_donut(used / quota), unsafe_allow_html=True)
    with c2:
        mb = used / 1e6
        used_txt = f"{mb:.1f}".replace(".", ",") if mb < 10 else f"{mb:,.0f}".replace(",", " ")
        quota_txt = (f"{quota / 1e9:g}" + " GB" if quota >= 1e8 else f"{quota / 1e6:g}" + " MB").replace(".", ",")
        st.markdown(f"**Tárhely:** {used_txt} MB / {quota_txt} foglalt ({len(rows)} ábra)")
        st.caption(f"Ha a foglaltság eléri a {round(100 * at)}%-ot, egy új ábra után a legrégebbi beszélgetések "
                   f"automatikusan törlődnek, amíg {round(100 * to)}% alá nem csökken. A benchmark-ábrák "
                   "megmaradnak; azokat a Benchmark oldalon lehet törölni.")


def library():
    top_l, top_r = st.columns([4, 1], vertical_alignment="center")
    with top_l:
        st.subheader("Könyvtár: minden elkészült ábra")
    with top_r:
        if st.button("Vissza", icon=":material/arrow_back:", width="stretch"):
            st.session_state["page"] = "main"
            st.rerun()
    storage_panel()
    items = [r["folder"] for r in store_rows(limit=5000) if r.get("ok")]
    if not items:
        st.info("Még nincs elkészült ábra.")
        return
    shown = st.session_state.setdefault("lib_shown", 12)
    cols = st.columns(3)
    for i, folder in enumerate(items[:shown]):
        with cols[i % 3]:
            with st.container(border=True):
                try:
                    get_store().fetch(folder, f"{NAME}.png")
                except _store.StoreUnavailable:
                    pass
                png = os.path.join(RESULTS, folder, f"{NAME}.png")
                if os.path.exists(png):
                    st.image(png, width="stretch")
                own = (st.session_state.get("meta", {}).get(folder) or {}).get("user_name") == current_user()
                st.caption(f"{FIELDS.get(field_of(folder), '')} · {when_of(folder)}" + (" · saját" if own else ""))
                st.write(title_of(folder, 90))
                if st.button("Megnyitás", key=f"libopen_{folder}", icon=":material/open_in_new:", width="stretch"):
                    st.session_state.update(view=folder, page="main")
                    st.rerun()
    if len(items) > shown:
        if st.button(f"Továbbiak betöltése ({len(items) - shown} még)", icon=":material/expand_more:"):
            st.session_state["lib_shown"] = shown + 12
            st.rerun()


# ---------------------------------------------------------------- page
if not login_ok():
    st.stop()
key = setting("ANTHROPIC_API_KEY")
if key:
    os.environ["ANTHROPIC_API_KEY"] = key

with st.sidebar:
    def new_figure():
        st.session_state.update(view=None, page="main", task="", own_solution="")
    st.button("Új ábra", icon=":material/add:", width="stretch", on_click=new_figure, type="primary")
    st.markdown("**Korábbi ábráim**")
    mine = runs(current_user())
    with st.container(key="history"):
        if not mine:
            st.caption("Még nincs elkészült ábra.")
        for folder in mine[:60]:
            ok = (st.session_state.get("meta", {}).get(folder) or {}).get("ok", False)
            label = title_of(folder, 48) + ("" if ok else "  (nem készült ábra)")
            if st.button(label, key=f"open_{folder}", width="stretch",
                         help=f"{FIELDS.get(field_of(folder), '')} · {when_of(folder)}"):
                st.session_state.update(view=folder, page="main")
                st.session_state["mode"] = field_of(folder)
    with st.container(key="libbar"):
        if st.button("Benchmark", icon=":material/analytics:", width="stretch", key="bench_open"):
            st.session_state["page"] = "bench"
        if st.button("Könyvtár", icon=":material/photo_library:", width="stretch"):
            st.session_state["page"] = "library"

header()
if st.session_state.get("store_problem"):
    st.warning("A közös ábratároló most nem érhető el, ezért csak az ebben a munkamenetben készült ábrák "
               "látszanak. (Az ingyenes Supabase-projekt egy hét használaton kívüli idő után szünetel; a "
               "Supabase felületén egy kattintással újraindítható.)")
    st.session_state.pop("store_problem", None)
if st.session_state.get("page") == "library":
    library()
    st.stop()
if st.session_state.get("page") == "bench":
    if admin_ok():
        bench_page()
    else:
        if st.button("Vissza", icon=":material/arrow_back:", key="bench_locked_back"):
            st.session_state["page"] = "main"
            st.rerun()
    st.stop()

category_bar()
mode = st.session_state.get("mode", "geometry")
if st.session_state.get("view"):                 # an earlier figure is open: only its thread
    show_thread(st.session_state["view"])
    st.stop()
task = st.text_area("Feladat szövege", height=200, key="task",
                    placeholder="Illeszd be a feladat szövegét. Az ábrára vonatkozó kéréseidet „Utasítás:” kezdetű "
                                "sorba írhatod, pl. „Utasítás: ne mutasd a megoldást”.")
with st.expander("Adj hozzá saját megoldásmenetet itt!", icon=":material/add:"):
    own = st.text_area("Saját megoldás", key="own_solution", height=160, label_visibility="collapsed",
                       placeholder="Ha megadod, az ábra a te jelöléseidet és megoldási menetedet követi.")
# the choices come back from the address after a reconnect, a refresh or the app waking up
_qp_bg, _qp_col = st.query_params.get("bg"), st.query_params.get("szin")
st.session_state.setdefault("bg", _qp_bg if _qp_bg in BACKGROUNDS else "white")
st.session_state.setdefault("colors", _qp_col if _qp_col in COLOR_MODES else "color")
row_left, row_right = st.columns([3, 1.4], vertical_alignment="center")
with row_left:
    with st.container(key="pillrow", horizontal=True):
        pill("bgbar", BACKGROUNDS, st.session_state["bg"], choose_bg, "bg")
        pill("colbar", COLOR_MODES, st.session_state["colors"], choose_colors, "col")
with row_right:
    with st.container(key="genbtn"):
        # never disabled: clicking it takes whatever is typed in the box (no Ctrl+Enter needed)
        go = st.button("Generál!", type="primary", width="stretch")
if go:
    if task.strip():
        run_task(task, st.session_state.get("own_solution", ""), mode)
    else:
        st.info("Írd be vagy illeszd be a feladat szövegét, majd kattints a Generál! gombra.")
