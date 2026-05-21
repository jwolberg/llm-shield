"""De-obfuscation engine (P2-T3).

Restores an LLM response back to real values for the user (PRD §7.6, challenge
R6). It runs **inside the trust boundary**, only for the response's own session.

Behaviour:
- Replaces every surrogate the session vault knows — both opaque tokens
  (``[PII_NAME_..]``) and realistic pseudonyms — with its raw value. Surrogates
  are replaced longest-first so a shorter one can't match inside a longer one.
  Plain substring replacement also restores **attached/inflected variants**
  (``[PII_NAME_x]'s`` -> ``Jane Doe's``).
- Leaves tokenless text untouched.
- Fail-safe: any leftover token (unknown to the vault, e.g. hallucinated by the
  LLM) is scrubbed to a marker so a raw token never reaches the user.

Known limitation: a pseudonym the model only partially echoes (e.g. just the
first name) won't be matched; and a very short surrogate could in theory collide
with an unrelated substring. Documented in docs/implementation-notes.md.
"""
from __future__ import annotations

from core.models import TOKEN_RE
from core.protocols import VaultProtocol

#: Replacement for tokens the vault cannot resolve (fail-safe; no token leaks).
UNKNOWN_TOKEN_MARKER = "[redacted]"


class Deobfuscator:
    async def restore(self, text: str, vault: VaultProtocol) -> str:
        surrogates = sorted(await vault.known_surrogates(), key=len, reverse=True)
        for surrogate in surrogates:
            if surrogate and surrogate in text:
                value = await vault.restore(surrogate)
                if value is not None:
                    text = text.replace(surrogate, value)
        # Any token still present is unknown/hallucinated -> never show it.
        return TOKEN_RE.sub(UNKNOWN_TOKEN_MARKER, text)
