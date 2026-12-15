# Kotegawa (BNF) crypto signal bot

A small **paper-trading** bot that applies Takashi Kotegawa's ("BNF") mean-reversion idea to crypto, sends a daily Telegram report, answers a Telegram menu, and writes an HTML dashboard.

> **DISCLAIMER:** paper trading only. This bot never places real orders, never connects to an exchange account or wallet, and holds no keys other than a Telegram bot token. Nothing here is financial advice. Use it at your own risk.

## Strategy

| | Rule |
|---|---|
| Deviation | daily close ÷ 25-day moving average − 1 |
| **Buy** | deviation ≤ **−20%** (price 20% below the 25-day MA) |
| **Sell** | price back at or above the 25-day MA, **or** −10% stop loss, **or** after 10 days |
| Coins | BTC, ETH, XRP (USD pairs) |
| Size | $1,000 notional per paper trade |

Prices are completed daily candles from Coinbase's public market-data API (no account needed). Parameters are constants at the top of `kotegawa_bnf_signal.py`.

### Backtest

On BTC during 2026 the −20% entry produced only **2 trades**, so the results prove nothing yet. The bot runs as paper trading to collect data before anyone draws conclusions.

## What it does

- **Daily report**: once a day, after the daily candle closes, it updates paper positions in `kotegawa_state.json` and sends a Telegram report (buy/sell signals, open positions, total paper P/L).
- **Telegram menu**: `/status` `/positions` `/trades` `/pnl` `/dashboard` `/rules` `/help`, plus inline buttons and the Telegram "Menu" button.
- **HTML dashboard**: after each run it writes `web/index.html`, a single self-contained page (inline SVG charts, no external scripts) with price, MA25, the buy line, trade markers and trade history.

Bot messages and the dashboard are in Greek.

## Files

| File | Purpose |
|---|---|
| `kotegawa_bnf_signal.py` | Daily run: signals, paper positions, Telegram report |
| `kotegawa_dashboard.py` | Writes `web/index.html` (called by the daily run) |
| `kotegawa_menu.py` | Telegram menu (long-polls `getUpdates`, read-only) |
| `run.sh` / `menu.sh` | Load settings from `ops.env` next to the script, then run the Python file |
| `ops.env.example` | Settings template |

## Setup

Requires Python 3.8+ (standard library only) and `flock` (util-linux) for the menu cron line.

1. Create a bot with [@BotFather](https://t.me/BotFather) and get your chat id (send the bot a message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates`).
2. Clone the repo and create your settings file:
   ```bash
   cp ops.env.example ops.env
   chmod 600 ops.env
   ```
   Fill in `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. `KOTEGAWA_DASHBOARD_URL` is optional.
3. Test without sending anything or changing saved state:
   ```bash
   python3 kotegawa_bnf_signal.py --dry-run
   ```
4. Register the Telegram menu commands once:
   ```bash
   ./menu.sh --set-commands
   ```
5. Add the two cron lines (`crontab -e`), replacing `/path/to/kotegawa-bnf-bot`:
   ```cron
   # daily report, 00:05 UTC (just after the daily candle closes)
   5 0 * * * /path/to/kotegawa-bnf-bot/run.sh >> /path/to/kotegawa-bnf-bot/cron.log 2>&1
   # Telegram menu: each run long-polls for ~55 s; flock prevents overlap
   * * * * * cd /path/to/kotegawa-bnf-bot && flock -n /tmp/kotegawa-menu.lock ./menu.sh >> menu.log 2>&1
   ```
   The first line assumes the server clock is UTC. Adjust the hour if it isn't.
6. Optional: serve `web/` privately, for example over Tailscale:
   ```bash
   sudo tailscale serve --bg --https=8444 /path/to/kotegawa-bnf-bot/web
   ```
   Then put that address in `KOTEGAWA_DASHBOARD_URL`.

Don't run `run.sh` by hand on a day the cron job also runs while a position is open: each run counts as one holding day.

## Security notes

- **Read-only menu**: the menu never opens, closes or changes positions and never writes `kotegawa_state.json`.
- **Owner only**: it answers only the chat in `TELEGRAM_CHAT_ID` and ignores every other chat.
- **One poller per token**: use a bot token that no other service polls with `getUpdates` and that has no webhook set, or the two will fight over updates.
- **Private dashboard**: serve it over Tailscale (tailnet only) or another private network. Serve only the `web/` folder, never the project folder, which contains `ops.env`.
- **Secrets stay local**: `ops.env`, state, logs and `web/` are in `.gitignore`. The scripts load only the variables they need from `ops.env`.

## License

MIT, see [LICENSE](LICENSE).
