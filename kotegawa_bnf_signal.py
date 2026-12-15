#!/usr/bin/env python3
"""
Kotegawa (BNF) mean-reversion signal bot (paper trading only, no real orders).

Strategy (Takashi Kotegawa / "BNF", adapted for crypto):
  - Deviation = daily close / 25-day moving average - 1
  - BUY signal  : deviation <= -20%
  - SELL signal : close back at/above the 25-day MA, OR 10 days held, OR -10% stop loss

Coins: Bitcoin, Ethereum, XRP. Runs once a day (cron). Sends a daily Telegram report.
Keeps a paper position per coin in kotegawa_state.json and a separate log per coin in logs/.

Setup: put TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in ops.env (see ops.env.example), then
  crontab:  5 0 * * *  /path/to/kotegawa-bnf-bot/run.sh >> /path/to/kotegawa-bnf-bot/cron.log 2>&1
  (00:05 UTC = shortly after the daily candle closes at 00:00 UTC)

Test without sending:  python3 kotegawa_bnf_signal.py --dry-run
"""
import json, os, sys, time, urllib.request, urllib.parse
from datetime import datetime, timezone
from pathlib import Path

COINS = ["BTC-USD", "ETH-USD", "XRP-USD"]
MA_DAYS = 25
ENTRY_DEV = -0.20     # buy when 20% below MA25
STOP_LOSS = -0.10     # sell if position down 10%
MAX_HOLD_DAYS = 10
PAPER_SIZE_USD = 1000 # notional per paper trade

BASE = Path(__file__).resolve().parent
STATE_FILE = BASE / "kotegawa_state.json"
LOG_DIR = BASE / "logs"
DRY_RUN = "--dry-run" in sys.argv


def usd(x):
    """$47,217 for BTC, $2.153 for XRP."""
    return f"${x:,.0f}" if x >= 100 else f"${x:,.4f}"


def log(coin, msg):
    LOG_DIR.mkdir(exist_ok=True)
    line = f"{datetime.now().isoformat(timespec='seconds')} {msg}"
    with open(LOG_DIR / f"{coin}.log", "a") as f:
        f.write(line + "\n")
    print(f"[{coin}] {line}")


def daily_closes(coin, days=120):
    """Completed daily closes from Coinbase public API, oldest first."""
    url = f"https://api.exchange.coinbase.com/products/{coin}/candles?granularity=86400"
    req = urllib.request.Request(url, headers={"User-Agent": "bnf-signal/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        rows = json.load(r)  # [time, low, high, open, close, volume], newest first
    today = int(time.time()) // 86400 * 86400
    rows = [x for x in rows if x[0] < today]  # drop today's unfinished candle
    rows.sort(key=lambda x: x[0])
    return [(datetime.fromtimestamp(x[0], timezone.utc).date().isoformat(), float(x[4]))
            for x in rows[-days:]]


def telegram(text):
    if DRY_RUN:
        print("---- TELEGRAM (dry run) ----\n" + text)
        return
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=20)


def main():
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    lines = []
    series = {}
    for coin in COINS:
        try:
            closes = daily_closes(coin)
        except Exception as e:
            log(coin, f"ERROR fetching data: {e}")
            lines.append(f"⚠️ {coin}: σφάλμα λήψης τιμών")
            continue
        series[coin] = closes
        day, price = closes[-1]
        ma = sum(c for _, c in closes[-MA_DAYS:]) / MA_DAYS
        dev = price / ma - 1
        pos = state.get(coin)
        name = coin.split("-")[0]
        log(coin, f"{day} close={price:.2f} ma25={ma:.2f} dev={dev*100:+.1f}%")

        if pos is None and dev <= ENTRY_DEV:
            state[coin] = {"entry_date": day, "entry": price, "days": 0}
            log(coin, f"PAPER BUY @ {price:.2f}")
            lines.append(f"🟢 <b>{name} ΣΗΜΑ ΑΓΟΡΑΣ</b> (paper)\n"
                         f"Τιμή {usd(price)} · {dev*100:+.1f}% κάτω από MA25 ({usd(ma)})\n"
                         f"Στόχος: επιστροφή στο MA25 · Stop: {usd(price*(1+STOP_LOSS))}")
        elif pos:
            pos["days"] += 1
            ret = price / pos["entry"] - 1
            reason = ("Επιστροφή στο MA25" if price >= ma else
                      "Stop loss" if ret <= STOP_LOSS else
                      f"Λήξη {MAX_HOLD_DAYS} ημερών" if pos["days"] >= MAX_HOLD_DAYS else None)
            if reason:
                pnl = PAPER_SIZE_USD * ret
                log(coin, f"PAPER SELL @ {price:.2f} ret={ret*100:+.1f}% reason={reason}")
                hist = state.setdefault("_history", [])
                hist.append({"coin": coin, **pos, "exit_date": day, "exit": price, "ret": ret})
                del state[coin]
                lines.append(f"🔴 <b>{name} ΣΗΜΑ ΠΩΛΗΣΗΣ</b> (paper) — {reason}\n"
                             f"Αγορά {usd(pos['entry'])} → Πώληση {usd(price)} · "
                             f"{ret*100:+.1f}% (${pnl:+,.0f} σε ${PAPER_SIZE_USD})")
            else:
                lines.append(f"⏳ {name} ανοιχτή θέση: {ret*100:+.1f}% · ημέρα {pos['days']}/{MAX_HOLD_DAYS}")
        else:
            lines.append(f"• {name} {usd(price)} · απόκλιση {dev*100:+.1f}% (σήμα στο {ENTRY_DEV*100:.0f}%)")

    if not DRY_RUN:  # a dry run never changes saved state
        STATE_FILE.write_text(json.dumps(state, indent=2))
    try:
        from kotegawa_dashboard import write_dashboard
        write_dashboard(BASE, series, state, {"ma_days": MA_DAYS, "entry_dev": ENTRY_DEV,
                        "stop": STOP_LOSS, "max_hold": MAX_HOLD_DAYS, "paper_size": PAPER_SIZE_USD})
    except Exception as e:
        print(f"dashboard not updated: {e}")
    hist = state.get("_history", [])
    total = sum(h["ret"] for h in hist) * PAPER_SIZE_USD
    footer = f"\nΣυναλλαγές: {len(hist)} · Paper P/L: ${total:+,.0f}"
    telegram("📊 <b>Kotegawa (BNF) Crypto — Ημερήσια αναφορά</b>\n" + "\n".join(lines) + footer)


if __name__ == "__main__":
    main()
