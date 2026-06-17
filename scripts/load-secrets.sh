# shellcheck shell=bash
# Load local secrets from the macOS Keychain into the current shell (dev tool).
#
# Keeps the OPENAI_API_KEY out of plaintext files: the canonical copy lives in
# the login Keychain (encrypted at rest), and this exports it for the current
# session only. settings.py's load_dotenv() won't overwrite an already-set env
# var, so this takes precedence over any .env.
#
# MUST be sourced (so the export survives in your shell), not executed:
#     source scripts/load-secrets.sh
#
# One-time store (replace sk-... with your project-scoped key):
#     security add-generic-password -a "$USER" -s openai-rag-shield -w 'sk-...'
# Rotate later (overwrite in place):
#     security add-generic-password -U -a "$USER" -s openai-rag-shield -w 'sk-...'

# Keychain service name; override with KEYCHAIN_SERVICE if you use another label.
_service="${KEYCHAIN_SERVICE:-openai-rag-shield}"

# Refuse to run as a subprocess — an export there would vanish on exit.
if [ "${BASH_SOURCE:-}" = "$0" ] || [ "${ZSH_EVAL_CONTEXT:-}" = "toplevel" ]; then
  echo "load-secrets.sh: source me, don't run me:  source scripts/load-secrets.sh" >&2
  exit 1
fi

_key="$(security find-generic-password -a "$USER" -s "$_service" -w 2>/dev/null)"
if [ -z "$_key" ]; then
  echo "load-secrets.sh: no key in Keychain under service '$_service'." >&2
  echo "  store one:  security add-generic-password -a \"\$USER\" -s $_service -w 'sk-...'" >&2
else
  export OPENAI_API_KEY="$_key"
  echo "load-secrets.sh: OPENAI_API_KEY loaded from Keychain ('$_service')."
fi

unset _service _key
