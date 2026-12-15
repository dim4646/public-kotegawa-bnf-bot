#!/usr/bin/env bash
# Daily Kotegawa paper-signal run. Takes only the Telegram vars from ops.env next to this script.
set -euo pipefail
cd "$(dirname "$0")"
eval "$(grep -E "^TELEGRAM_(BOT_TOKEN|CHAT_ID)=" ops.env | sed "s/^/export /")"
: "${TELEGRAM_BOT_TOKEN:?missing in ops.env}" "${TELEGRAM_CHAT_ID:?missing in ops.env}"
exec python3 kotegawa_bnf_signal.py "$@"
