"""Shared visual identity for the RAG-Shield Streamlit consoles.

A *theme + polish* layer (not a custom component framework): `.streamlit/config.toml`
supplies base colors; this module injects a small CSS layer (the IBM Plex type
system, surface refinements, a subtle entrance fade, the entity-highlight legend)
and renders one branded header so the privileged Operator console and the
shareable View A audit console read as a single product.

Design language (see also docs/USERS.md):
  • IBM Plex Sans for UI, IBM Plex Mono for tokens/payloads — a technical, precise
    voice that suits a security gateway.
  • Ink-on-cool-white surfaces, one confident teal accent for "verified / secure".
  • Green = kept clinical fact · amber = obfuscated identifier · red = privileged /
    blocked. These semantics are shared with console.py's entity marks.

Everything here is injected at runtime via ``st.markdown``/``unsafe_allow_html``,
so it works identically whether the app is launched locally, in Docker, or under
Streamlit's AppTest — no dependency on the current working directory.
"""
from __future__ import annotations

# Brand tokens — kept in one place so both consoles stay in lockstep.
TEAL = "#0f766e"  # primary accent: verified / secure
TEAL_DEEP = "#0b5b54"
INK = "#0f172a"  # slate-900 body text
MUTED = "#64748b"  # slate-500 captions / secondary
KEEP = "#0f5132"  # green text — kept clinical fact
KEEP_BG = "#dcf5e3"
OBF = "#7a5200"  # amber text — obfuscated identifier
OBF_BG = "#ffe8a3"
DANGER = "#b42318"  # red — privileged / blocked

_FONT_IMPORT = (
    "@import url('https://fonts.googleapis.com/css2?"
    "family=IBM+Plex+Mono:wght@400;500;600&"
    "family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');"
)


def inject_styles(st) -> None:
    """Inject the shared CSS layer. Call once, right after ``set_page_config``."""
    st.markdown(
        f"""
        <style>
        {_FONT_IMPORT}

        /* ---- Type system: IBM Plex Sans for UI, Plex Mono for tokens ------- */
        html, body, [class*="st-"], .stMarkdown, .stApp {{
            font-family: 'IBM Plex Sans', system-ui, sans-serif;
        }}
        h1, h2, h3, h4 {{
            font-family: 'IBM Plex Sans', system-ui, sans-serif;
            letter-spacing: -0.012em;
            color: {INK};
        }}
        h1 {{ font-weight: 700; }}
        h2, h3 {{ font-weight: 600; }}
        code, pre, .stCode, .stCode code, [data-testid="stCodeBlock"] code {{
            font-family: 'IBM Plex Mono', ui-monospace, monospace !important;
            font-size: 0.86rem;
        }}

        /* ---- Surface: tighten the top padding, calm the canvas ------------- */
        .block-container {{ padding-top: 2.4rem; max-width: 1100px; }}
        .stApp {{ animation: rsFade 0.45s ease-out; }}
        @keyframes rsFade {{ from {{ opacity: 0; transform: translateY(4px); }}
                             to {{ opacity: 1; transform: none; }} }}

        /* ---- Captions: quieter, used as section labels -------------------- */
        [data-testid="stCaptionContainer"] {{ color: {MUTED}; }}

        /* ---- Buttons: teal fill, gentle hover lift ------------------------ */
        .stButton > button {{
            background: {TEAL};
            color: #fff;
            border: 1px solid {TEAL_DEEP};
            border-radius: 8px;
            font-weight: 600;
            padding: 0.5rem 1.1rem;
            transition: transform 0.12s ease, box-shadow 0.12s ease, background 0.12s ease;
        }}
        .stButton > button:hover {{
            background: {TEAL_DEEP};
            transform: translateY(-1px);
            box-shadow: 0 4px 14px rgba(15, 118, 110, 0.28);
            color: #fff;
        }}
        .stButton > button:focus {{ box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.35); }}

        /* ---- Tabs: teal active underline ---------------------------------- */
        .stTabs [data-baseweb="tab-highlight"] {{ background-color: {TEAL}; }}
        .stTabs [aria-selected="true"] {{ color: {TEAL_DEEP}; font-weight: 600; }}

        /* ---- Code blocks: hairline border so payloads read as artifacts --- */
        [data-testid="stCodeBlock"] {{
            border: 1px solid #d8dee6;
            border-radius: 8px;
        }}

        /* ---- Branded header ----------------------------------------------- */
        .rs-header {{
            display: flex; align-items: center; gap: 0.85rem;
            padding-bottom: 0.6rem; margin-bottom: 0.4rem;
            border-bottom: 1px solid #e2e8f0;
        }}
        .rs-shield {{
            flex: 0 0 auto; width: 38px; height: 38px;
            display: grid; place-items: center;
            background: linear-gradient(135deg, {TEAL}, {TEAL_DEEP});
            border-radius: 10px; color: #fff;
            box-shadow: 0 3px 10px rgba(15, 118, 110, 0.30);
        }}
        .rs-shield svg {{ width: 22px; height: 22px; }}
        .rs-titles {{ display: flex; flex-direction: column; line-height: 1.2; }}
        .rs-wordmark {{ font-size: 1.45rem; font-weight: 700; color: {INK};
                        letter-spacing: -0.02em; }}
        .rs-wordmark b {{ color: {TEAL}; font-weight: 700; }}
        .rs-subtitle {{ font-size: 0.86rem; color: {MUTED}; font-weight: 500; }}
        .rs-badge {{
            margin-left: auto; align-self: center;
            font-size: 0.72rem; font-weight: 600; letter-spacing: 0.06em;
            text-transform: uppercase; padding: 0.3rem 0.7rem; border-radius: 999px;
            white-space: nowrap;
        }}
        .rs-badge--privileged {{ background: #fdeceb; color: {DANGER};
                                 border: 1px solid #f3c0bb; }}
        .rs-badge--shareable {{ background: #e6f4f2; color: {TEAL_DEEP};
                                border: 1px solid #b6e0da; }}

        /* ---- Entity-highlight legend (mirrors console.py marks) ------------ */
        .rs-legend {{
            display: flex; gap: 1.1rem; flex-wrap: wrap;
            font-size: 0.8rem; color: {MUTED}; margin: 0.15rem 0 0.5rem;
        }}
        .rs-legend span {{ display: inline-flex; align-items: center; gap: 0.4rem; }}
        .rs-chip {{ width: 0.95rem; height: 0.95rem; border-radius: 3px;
                    display: inline-block; }}
        .rs-chip--keep {{ background: {KEEP_BG}; border: 1px solid #a6e0b8; }}
        .rs-chip--obf {{ background: {OBF_BG}; border: 1px solid #f0cf7a; }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# Lock-shield glyph — a single inline SVG so the header needs no asset files.
_SHIELD_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M12 2 4 5v6c0 5 3.5 8.5 8 11 4.5-2.5 8-6 8-11V5l-8-3Z"/>'
    '<rect x="9" y="11" width="6" height="5" rx="1"/>'
    '<path d="M10.5 11V9.5a1.5 1.5 0 0 1 3 0V11"/>'
    "</svg>"
)


def render_header(st, *, subtitle: str, badge: str, privileged: bool) -> None:
    """Render the shared branded header.

    ``privileged`` selects the red PRIVILEGED treatment (Operator console) vs.
    the teal SHAREABLE treatment (View A) — visibly the same product, different
    trust posture.
    """
    kind = "privileged" if privileged else "shareable"
    st.markdown(
        f"""
        <div class="rs-header">
          <div class="rs-shield">{_SHIELD_SVG}</div>
          <div class="rs-titles">
            <span class="rs-wordmark">RAG<b>-Shield</b></span>
            <span class="rs-subtitle">{subtitle}</span>
          </div>
          <span class="rs-badge rs-badge--{kind}">{badge}</span>
        </div>
        """,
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
