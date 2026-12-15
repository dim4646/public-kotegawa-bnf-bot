#!/usr/bin/env bash
# Kotegawa Telegram menu (cron, every minute). Takes only the Telegram vars and dashboard URL from ops.env next to this script.
set -euo pipefail
cd "$(dirname "$0")"
eval "$(grep -E "^(TELEGRAM_BOT_TOKEN|TELEGRAM_CHAT_ID|KOTEGAWA_DASHBOARD_URL)=" ops.env | sed "s/^/export /")"
: "${TELEGRAM_BOT_TOKEN:?missing in ops.env}" "${TELEGRAM_CHAT_ID:?missing in ops.env}"
exec python3 kotegawa_menu.py "$@"
