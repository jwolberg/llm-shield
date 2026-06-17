#!/usr/bin/env python3
"""Render README.md to a standalone, styled README.html (dev tool).

The canonical document is README.md; this produces a shareable HTML copy with
tables and fenced code blocks rendered. Needs the `markdown` package (a dev-only
dependency).

Usage:
    python3 scripts/make_readme_html.py
"""
from __future__ import annotations

from pathlib import Path

import markdown

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "README.md"
_OUT = _ROOT / "README.html"

_CSS = """
<style>
  body { font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
         max-width: 920px; margin: 2rem auto; padding: 0 1rem; line-height: 1.55; color: #1b1f23; }
  h1, h2, h3 { line-height: 1.25; }
  h1 { border-bottom: 1px solid #e1e4e8; padding-bottom: .3em; }
  h2 { border-bottom: 1px solid #eaecef; padding-bottom: .3em; margin-top: 2rem; }
  code { background: #f6f8fa; padding: .15em .35em; border-radius: 4px; font-size: 90%; }
  pre { background: #f6f8fa; padding: 1rem; border-radius: 6px; overflow: auto; }
  pre code { background: none; padding: 0; }
  table { border-collapse: collapse; width: 100%; margin: 1rem 0; }
  th, td { border: 1px solid #d0d7de; padding: .45rem .6rem;
           text-align: left; vertical-align: top; }
  th { background: #f6f8fa; }
  blockquote { color: #57606a; border-left: .25em solid #d0d7de; padding: 0 1em; margin: 0; }
</style>
"""


def main() -> None:
    body = markdown.markdown(
        _SRC.read_text(encoding="utf-8"),
        extensions=["tables", "fenced_code", "sane_lists", "toc"],
    )
    doc = (
        "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>LLM-Shield — Secure Context Pipeline (README)</title>\n"
        f"{_CSS}\n</head>\n<body>\n{body}\n</body>\n</html>\n"
    )
    _OUT.write_text(doc, encoding="utf-8")
    print(f"wrote {_OUT} ({len(doc):,} bytes)")


if __name__ == "__main__":
    main()
