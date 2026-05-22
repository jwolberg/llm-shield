"""De-obfuscation engine (P2-T3).

Restores an LLM response back to real values for the user (PRD §7.6, challenge
R6). It runs **inside the trust boundary**, only for the response's own session.

Behaviour:
- Replaces every surrogate the session vault knows — both opaque tokens
  (``[PII_NAME_..]``) and realistic pseudonyms — with its raw value, in a
  **single non-cascading pass**. All surrogates are matched by one alternation
  regex (longest-first, so a shorter surrogate can't match inside a longer one),
  and each matched region is replaced exactly once: restored text is never
  re-scanned, so a restored raw value that happens to equal another surrogate is
  not replaced again (which would splice a different real value into the output).
- Matching is **word-boundary anchored**, so a short pseudonym (``Sam``) is not
  rewritten inside an unrelated word (``Samsung``). Attached forms still restore
  (``[PII_NAME_x]'s`` -> ``Jane Doe's``), because the trailing apostrophe is a
  non-word character.
- Leaves tokenless text untouched.
- Fail-safe: any leftover token (unknown to the vault, e.g. hallucinated by the
  LLM, or present after the vault was destroyed) is scrubbed to a marker so a raw
  token never reaches the user.

Known limitation: a pseudonym the model only partially echoes (e.g. just the
first name) or rewords won't be matched — true morphological inflection and
co-reference are not handled. Documented in docs/implementation-notes.md and
docs/review-findings.md.
"""
from __future__ import annotations

import re

from core.models import TOKEN_RE
from core.protocols import VaultProtocol

#: Replacement for tokens the vault cannot resolve (fail-safe; no token leaks).
UNKNOWN_TOKEN_MARKER = "[redacted]"


class Deobfuscator:
    async def restore(self, text: str, vault: VaultProtocol) -> str:
        surrogates = [s for s in await vault.known_surrogates() if s]
        if surrogates:
            # Longest-first so the alternation prefers a longer surrogate over a
            # shorter one that is its prefix. Resolve each value once up front.
            surrogates.sort(key=len, reverse=True)
            values = {s: await vault.restore(s) for s in surrogates}
            pattern = re.compile(
                r"(?<!\w)(?:" + "|".join(re.escape(s) for s in surrogates) + r")(?!\w)"
            )

            def _replace(match: re.Match[str]) -> str:
                value = values.get(match.group(0))
                return value if value is not None else match.group(0)

            text = pattern.sub(_replace, text)
        # Any token still present is unknown/hallucinated -> never show it.
        return TOKEN_RE.sub(UNKNOWN_TOKEN_MARKER, text)
