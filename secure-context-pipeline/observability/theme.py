"""Shared visual identity for the RAG-Shield Streamlit consoles.

A *theme + polish* layer (not a custom component framework): `.streamlit/config.toml`
supplies base colors; this module injects a small CSS layer and renders the branded
chrome so the privileged Operator console and the shareable View A audit console
read as a single product.

Design language — warm editorial (per the reference mock):
  • Two-tone surface: a **beige sidebar** against a **white main** panel.
  • Fraunces (serif) for display/wordmark/headings; Hanken Grotesk for UI/body;
    IBM Plex Mono for tokens/payloads. One leaf-**sage** accent.
  • Sidebar nav rows (active = white pill), pill controls, near-black primary
    buttons, large soft-rounded cards, hairline borders, flat and calm.
  • Green = kept clinical fact · amber = obfuscated identifier · red = privileged /
    blocked. These entity semantics are shared with console.py's marks.

Everything here is injected at runtime via ``st.markdown``/``unsafe_allow_html``,
so it works identically whether launched locally, in Docker, or under Streamlit's
AppTest — no dependency on the current working directory.
"""
from __future__ import annotations

# Brand tokens — one place so both consoles stay in lockstep.
PAPER = "#f5f3ec"  # warm cream — the sidebar surface
CARD = "#fbfaf6"  # lighter paper for cards / inputs on white
LINE = "#e6e2d6"  # hairline border
INK = "#23211c"  # warm near-black body text
MUTED = "#8d8779"  # warm gray — captions, section labels
SAGE = "#5d7850"  # primary accent: leaf sage-green
SAGE_DEEP = "#435c38"
SAGE_TINT = "#e7eede"  # active pill / badge fill
SAGE_LINE = "#cbdabb"
BTN = "#211f19"  # near-black primary button
KEEP = "#3f5132"  # green text — kept clinical fact
KEEP_BG = "#e3ecd9"
KEEP_LINE = "#c4d4ad"
OBF = "#6f5410"  # amber text — obfuscated identifier
OBF_BG = "#f6e7bf"
OBF_LINE = "#e6cf94"
DANGER = "#9a3b2e"  # warm red — privileged / blocked

_FONT_IMPORT = (
    "@import url('https://fonts.googleapis.com/css2?"
    "family=Fraunces:opsz,wght@9..144,400..600&"  # range tuple — discrete wghts failed to load
    "family=Hanken+Grotesk:wght@400;500;600;700&"
    "family=IBM+Plex+Mono:wght@400;500&display=swap');"
)


def inject_styles(st) -> None:
    """Inject the shared CSS layer. Call once, right after ``set_page_config``."""
    st.markdown(
        f"""
        <style>
        {_FONT_IMPORT}

        /* ---- Type system: serif display, humanist-sans UI, mono tokens ---- */
        html, body, [class*="st-"], .stMarkdown, .stApp {{
            font-family: 'Hanken Grotesk', system-ui, sans-serif;
            color: {INK};
        }}
        h1, h2, h3, h4, .rs-serif {{
            font-family: 'Fraunces', Georgia, serif;
            font-weight: 500; letter-spacing: -0.01em; color: {INK};
            font-optical-sizing: auto;
        }}
        code, pre, .stCode, .stCode code, [data-testid="stCodeBlock"] code {{
            font-family: 'IBM Plex Mono', ui-monospace, monospace !important;
            font-size: 0.84rem;
        }}
        /* Material icon spans (e.g. the sidebar collapse control) carry st-emotion-*
           classes, so the broad font rule above clobbers their icon font and the raw
           ligature text leaks through ("keyboard_double_arrow_left"). Restore it. */
        [data-testid="stIconMaterial"] {{
            font-family: 'Material Symbols Rounded', 'Material Symbols Outlined',
                         'Material Icons' !important;
        }}

        /* ---- Two-tone surface: white main, beige sidebar ----------------- */
        .stApp {{ background: #ffffff; animation: rsFade 0.5s ease-out; }}
        [data-testid="stHeader"] {{ background: transparent; }}
        [data-testid="stSidebar"] {{ background: {PAPER}; border-right: 1px solid {LINE}; }}
        [data-testid="stSidebar"] .block-container {{ padding-top: 1.5rem; }}
        .block-container {{ padding-top: 2rem; max-width: 1040px; }}
        @keyframes rsFade {{ from {{ opacity: 0; transform: translateY(5px); }}
                             to {{ opacity: 1; transform: none; }} }}

        /* ---- Captions / labels: warm muted ------------------------------- */
        [data-testid="stCaptionContainer"] {{ color: {MUTED}; }}

        /* ---- Primary buttons: near-black pill ---------------------------- */
        .stButton > button {{
            background: {BTN}; color: #faf8f2;
            border: 1px solid {BTN}; border-radius: 999px;
            font-weight: 600; padding: 0.55rem 1.4rem;
            transition: transform 0.12s ease, box-shadow 0.12s ease, opacity 0.12s ease;
        }}
        .stButton > button:hover {{
            opacity: 0.92; transform: translateY(-1px);
            box-shadow: 0 5px 16px rgba(33, 31, 25, 0.22); color: #fff;
        }}
        .stButton > button:focus {{ box-shadow: 0 0 0 3px rgba(93, 120, 80, 0.4); }}

        /* ---- Cards: code blocks, inputs, metrics, frames as paper tiles --- */
        [data-testid="stCodeBlock"] {{
            background: {CARD}; border: 1px solid {LINE}; border-radius: 16px;
        }}
        [data-testid="stTextInput"] input,
        [data-baseweb="select"] > div {{
            border-radius: 12px !important; background: {CARD};
        }}
        [data-testid="stDataFrame"] {{ border-radius: 14px; overflow: hidden;
                                       border: 1px solid {LINE}; }}
        [data-testid="stMetric"] {{
            background: {CARD}; border: 1px solid {LINE}; border-radius: 14px;
            padding: 0.85rem 1rem;
        }}
        /* Halve the metric value text (default 36px) — keeps long values like a
           filename from dominating the Source-tab cards. */
        [data-testid="stMetricValue"] {{ font-size: 18px !important; }}
        [data-testid="stAlert"] {{ border-radius: 14px; }}

        /* ---- Composer card (operator console): beige box, white controls --
           st.container(border=True) renders as a transparent stVerticalBlock, so
           target it by its key class (st-key-composer) to fill it #f0efe9 — the
           same color as the upload box below. */
        .st-key-composer {{
            background: #f0efe9 !important; border: 1px solid #ddd7c8 !important;
            border-radius: 22px !important;
        }}
        .st-key-composer [data-baseweb="select"] > div {{
            background: #fff; border-color: {LINE}; border-radius: 12px;
        }}
        /* Persona selector: compact pill with a leading status dot, like the target. */
        .st-key-op_persona {{ max-width: 215px; }}
        .st-key-op_persona [data-baseweb="select"] > div {{
            background: #dfe1da !important; border-color: #d2d5cb !important;
            border-radius: 999px !important; position: relative; padding-left: 1.5rem;
        }}
        .st-key-op_persona [data-baseweb="select"] > div::before {{
            content: ""; position: absolute; left: 0.8rem; top: 50%;
            transform: translateY(-50%); width: 7px; height: 7px; border-radius: 50%;
            background: #598070;
        }}
        .st-key-op_persona [data-baseweb="select"] *,
        .st-key-op_persona [data-baseweb="select"] input {{
            color: #598070 !important; fill: #598070 !important;
            -webkit-text-fill-color: #598070 !important;
        }}
        /* The selected-value text element (st-emotion-cache-q8yx36 e1fxfrsf0).
           Scoped to the persona selector so File Search keeps its dark text. NOTE:
           st-emotion-cache-* hashes are build-specific and can change on a Streamlit
           upgrade — this rule may then need the new class name. */
        .st-key-op_persona .st-emotion-cache-q8yx36 {{
            color: #598070 !important; -webkit-text-fill-color: #598070 !important;
        }}
        .st-key-composer [data-testid="stTextInput"] input {{
            background: #fff; border: 1px solid {LINE}; border-radius: 14px;
            font-size: 1.02rem; padding: 0.7rem 0.95rem;
        }}
        [data-testid="stTextInput"] input::placeholder {{
            font-style: italic; color: {MUTED};
        }}
        /* dark circular send button with a white up-arrow */
        .st-key-send_btn button {{
            background: {BTN} !important; border: 1px solid {BTN} !important;
            border-radius: 50% !important; width: 46px; height: 46px; min-width: 46px;
            padding: 0; font-size: 1.15rem; line-height: 1;
        }}
        .st-key-send_btn button,
        .st-key-send_btn button *,
        .st-key-send_btn button:hover,
        .st-key-send_btn button:hover * {{
            color: #fff !important; -webkit-text-fill-color: #fff !important;
        }}
        .st-key-send_btn button:hover {{ opacity: 0.92; }}
        /* suggestion chips → outlined light pills, not the near-black default */
        [class*="st-key-chip"] button {{
            background: #fff !important; color: {INK} !important;
            border: 1px solid {LINE} !important; border-radius: 999px !important;
            font-weight: 500 !important; box-shadow: none !important;
        }}
        [class*="st-key-chip"] button:hover {{
            border-color: {SAGE} !important; color: {SAGE_DEEP} !important;
            transform: none !important;
        }}
        /* Upload section — same #f0efe9 as the composer card above. The inner
           details/summary default to the theme's secondaryBackgroundColor, so
           override them too, or the box reads darker than the composer. */
        [data-testid="stExpander"] {{
            border: 1px solid {LINE}; border-radius: 16px;
        }}
        [data-testid="stExpander"],
        [data-testid="stExpander"] details,
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] details > div {{
            background: #f0efe9 !important;
        }}
        [data-testid="stExpander"] [data-testid="stFileUploaderDropzone"] {{
            background: #fff !important; border-radius: 12px;
        }}

        /* ---- Sidebar brand ----------------------------------------------- */
        .rs-sb-brand {{ display: flex; align-items: center; gap: 0.55rem;
                        padding: 0 0.2rem 0.6rem; }}
        .rs-mark {{ color: {SAGE}; display: grid; place-items: center; }}
        .rs-mark svg {{ width: 25px; height: 25px; }}
        .rs-wordmark {{ font-family: 'Fraunces', Georgia, serif; font-size: 1.28rem;
                        font-weight: 600; color: {INK}; line-height: 1.05; }}
        .rs-wordmark b {{ color: {SAGE}; font-weight: 600; }}
        .rs-tagline {{ font-size: 0.6rem; letter-spacing: 0.15em; text-transform: uppercase;
                       color: {MUTED}; }}
        .rs-navlabel {{ font-size: 0.66rem; letter-spacing: 0.14em; text-transform: uppercase;
                        color: {MUTED}; font-weight: 600; margin: 0.6rem 0.3rem 0.2rem; }}

        /* "+ New Chat" — dark pill at the top of the sidebar. */
        .st-key-new_chat button {{
            background: {BTN} !important; border: 1px solid {BTN} !important;
            border-radius: 999px !important; font-weight: 600 !important;
            width: 100%; justify-content: flex-start; padding: 0.55rem 1rem;
        }}
        .st-key-new_chat button,
        .st-key-new_chat button * {{
            color: #faf8f2 !important; -webkit-text-fill-color: #faf8f2 !important;
        }}
        .st-key-new_chat button:hover {{ opacity: 0.92; }}

        /* ---- Sidebar nav (st.radio styled as a nav list) ----------------- */
        [data-testid="stSidebar"] [role="radiogroup"] {{ gap: 0.1rem; }}
        [data-testid="stSidebar"] [role="radiogroup"] > label {{
            width: 100%; padding: 0.45rem 0.65rem; border-radius: 10px;
            border: 1px solid transparent; cursor: pointer;
            transition: background 0.12s ease, border-color 0.12s ease;
        }}
        [data-testid="stSidebar"] [role="radiogroup"] > label:hover {{
            background: rgba(33, 31, 25, 0.045);
        }}
        [data-testid="stSidebar"] [role="radiogroup"] > label:has(input:checked) {{
            background: #ffffff; border-color: {LINE};
            box-shadow: 0 1px 3px rgba(33, 31, 25, 0.07);
        }}
        /* hide the radio circle; keep the text */
        [data-testid="stSidebar"] [role="radiogroup"] > label > div:first-child {{ display: none; }}
        [data-testid="stSidebar"] [role="radiogroup"] label p {{
            font-weight: 500; color: #9f9e98; font-size: 0.92rem;
        }}
        [data-testid="stSidebar"] [role="radiogroup"] > label:has(input:checked) p {{
            color: {SAGE_DEEP}; font-weight: 600;
        }}

        /* ---- Badge pill (top-right of main / in operator masthead) ------- */
        .rs-badge {{
            display: inline-flex; align-items: center; gap: 0.45rem;
            font-size: 0.7rem; font-weight: 600; letter-spacing: 0.07em;
            text-transform: uppercase; padding: 0.34rem 0.8rem; border-radius: 999px;
            white-space: nowrap;
        }}
        .rs-badge .rs-dot {{ width: 7px; height: 7px; border-radius: 50%;
                             background: currentColor; opacity: 0.9; }}
        .rs-badge--privileged {{ background: #f3e2dd; color: {DANGER};
                                 border: 1px solid #e3c3bb; }}
        .rs-badge--shareable {{ background: {SAGE_TINT}; color: {SAGE_DEEP};
                                border: 1px solid {SAGE_LINE}; }}
        .rs-badge--neutral {{ background: #fff; color: {INK}; border: 1px solid {LINE};
                              text-transform: none; letter-spacing: 0; font-weight: 500;
                              font-size: 0.78rem; }}

        /* ---- Main hero (centered headline + subtitle, no glyph) ---------- */
        .rs-mainbar {{ display: flex; justify-content: flex-end; }}
        .rs-topbar {{ display: flex; align-items: center; justify-content: space-between;
                      padding-bottom: 0.9rem; border-bottom: 1px solid {LINE}; }}
        .rs-topbar .rs-sb-brand {{ padding: 0; }}
        .rs-hero {{ text-align: center; margin: 1.2rem 0 1.5rem; }}
        .rs-glyph {{ color: {SAGE}; margin-bottom: 0.35rem; }}
        .rs-glyph svg {{ width: 17px; height: 17px; }}
        /* !important: Streamlit's markdown-heading styles are more specific than a
           bare class, so without it the hero falls back to the default sans. Both
           the audit and operator heroes share this 1.6rem serif. */
        .rs-headline {{ font-family: 'Fraunces', Georgia, serif !important;
                        font-size: 1.6rem !important; font-weight: 500; color: {INK};
                        margin: 0; letter-spacing: -0.015em; font-optical-sizing: auto; }}
        /* !important so the auto side-margins win over Streamlit's markdown <p>
           rule — otherwise the max-width block pins left instead of centering. */
        .rs-subtitle {{ color: {MUTED}; font-size: 0.9rem; margin: 0.35rem auto 0 !important;
                        max-width: 520px; line-height: 1.5; }}
        /* Compact, restrained hero (operator console) — tighter margins/subtitle. */
        .rs-hero--compact {{ margin: 1rem 0 1.4rem; }}
        .rs-hero--compact .rs-subtitle {{ font-size: 0.85rem; max-width: 460px; }}

        /* ---- Entity-highlight legend (mirrors console.py marks) ---------- */
        .rs-legend {{ display: flex; gap: 1.2rem; flex-wrap: wrap;
                      font-size: 0.8rem; color: {MUTED}; margin: 0.2rem 0 0.6rem; }}
        .rs-legend span {{ display: inline-flex; align-items: center; gap: 0.45rem; }}
        .rs-chip {{ width: 0.95rem; height: 0.95rem; border-radius: 4px; display: inline-block; }}
        .rs-chip--keep {{ background: {KEEP_BG}; border: 1px solid {KEEP_LINE}; }}
        .rs-chip--obf {{ background: {OBF_BG}; border: 1px solid {OBF_LINE}; }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# Thin-line shield mark — a single inline SVG so the header needs no asset files.
_SHIELD_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M12 2.5 4.5 5.3v5.6c0 4.6 3.2 7.9 7.5 10.1 4.3-2.2 7.5-5.5 7.5-10.1V5.3L12 2.5Z"/>'
    '<path d="m8.8 12 2.2 2.2 4.2-4.4"/>'
    "</svg>"
)

# Four-point sparkle glyph for the centered hero.
_SPARKLE_SVG = (
    '<svg viewBox="0 0 24 24" fill="currentColor">'
    "<path d=\"M12 2c.4 4.6 1.4 5.6 6 6-4.6.4-5.6 1.4-6 6-.4-4.6-1.4-5.6-6-6 "
    '4.6-.4 5.6-1.4 6-6Z"/>'
    "</svg>"
)

_BRAND_HTML = (
    '<div class="rs-sb-brand">'
    f'<span class="rs-mark">{_SHIELD_SVG}</span>'
    '<div><div class="rs-wordmark">RAG<b>-Shield</b></div>'
    '<div class="rs-tagline">Secure Context Gateway</div></div>'
    "</div>"
)


def _badge_html(badge: str, badge_kind: str) -> str:
    # Neutral (model-selector) pills carry no status dot; status pills do.
    dot = "" if badge_kind == "neutral" else '<i class="rs-dot"></i>'
    return f'<span class="rs-badge rs-badge--{badge_kind}">{dot}{badge}</span>'


def _hero_html(headline: str, subtitle: str, glyph: bool, compact: bool = False) -> str:
    glyph_html = f'<div class="rs-glyph">{_SPARKLE_SVG}</div>' if glyph else ""
    cls = "rs-hero rs-hero--compact" if compact else "rs-hero"
    return (
        f'<div class="{cls}">{glyph_html}'
        f'<h1 class="rs-headline">{headline}</h1>'
        f'<p class="rs-subtitle">{subtitle}</p></div>'
    )


def render_sidebar_brand(st) -> None:
    """Render the RAG-Shield brand block at the top of the sidebar (audit console)."""
    st.sidebar.markdown(_BRAND_HTML, unsafe_allow_html=True)


def render_hero(
    st,
    *,
    headline: str,
    subtitle: str,
    badge: str = "",
    badge_kind: str = "shareable",
    glyph: bool = False,
    compact: bool = False,
) -> None:
    """Render the main-panel hero: an optional right-aligned badge, then a centered
    headline. For a brand-in-the-sidebar layout (the audit console, and the embedded
    Operator page). Pass an empty ``badge`` to omit the top-right pill. ``badge_kind``
    is one of ``shareable`` / ``privileged`` / ``neutral``.
    """
    mainbar = f'<div class="rs-mainbar">{_badge_html(badge, badge_kind)}</div>' if badge else ""
    st.markdown(mainbar + _hero_html(headline, subtitle, glyph, compact), unsafe_allow_html=True)


def render_header(
    st,
    *,
    headline: str,
    subtitle: str,
    badge: str,
    badge_kind: str,
    glyph: bool = False,
    compact: bool = False,
) -> None:
    """Render a top masthead (brand bar + centered hero) for a sidebar-less page.

    Used by the Operator console, a single linear flow. ``badge_kind`` selects the
    top-right pill style (``neutral`` mirrors the reference's model selector);
    ``compact`` renders a smaller, restrained hero.
    """
    st.markdown(
        f'<div class="rs-topbar">{_BRAND_HTML}{_badge_html(badge, badge_kind)}</div>'
        f"{_hero_html(headline, subtitle, glyph, compact)}",
        unsafe_allow_html=True,
    )


def render_entity_legend(st) -> None:
    """Small legend explaining the green-kept / amber-obfuscated entity marks."""
    st.markdown(
        '<div class="rs-legend">'
        '<span><i class="rs-chip rs-chip--keep"></i>kept visible '
        "(de-identified clinical fact)</span>"
        '<span><i class="rs-chip rs-chip--obf"></i>obfuscated (identifier)</span>'
        "</div>",
        unsafe_allow_html=True,
    )
