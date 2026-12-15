#!/usr/bin/env python3
"""
Kotegawa (BNF) Telegram menu: answers commands and menu buttons.

Read-only: it never opens, closes or changes paper positions, and never touches
kotegawa_state.json. It only answers the chat in TELEGRAM_CHAT_ID; everything else is ignored.

Run from cron every minute (it long-polls for ~55 s, so replies are near instant):
  * * * * *  cd /path/to/kotegawa-bnf-bot && flock -n /tmp/kotegawa-menu.lock ./menu.sh >> menu.log 2>&1
First-time setup of the Telegram "Menu" button:  python3 kotegawa_menu.py --set-commands
"""
import json, os, sys, time, urllib.parse, urllib.request
from pathlib import Path

import kotegawa_bnf_signal as bot  # reuse settings, price fetch and formatting

BASE = Path(__file__).resolve().parent
OFFSET_FILE = BASE / "menu_offset.json"
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT = str(os.environ["TELEGRAM_CHAT_ID"])
DASHBOARD_URL = os.environ.get("KOTEGAWA_DASHBOARD_URL", "")
RUN_SECONDS = 55

COMMANDS = [
    ("status", "Τιμές και απόσταση από το σήμα"),
    ("positions", "Ανοιχτές εικονικές θέσεις"),
    ("trades", "Ιστορικό συναλλαγών"),
    ("pnl", "Σύνολο εικονικού κέρδους/ζημιάς"),
    ("dashboard", "Σύνδεσμος για το dashboard"),
    ("rules", "Οι κανόνες της στρατηγικής"),
    ("help", "Το μενού"),
]
KEYBOARD = {"inline_keyboard": [
    [{"text": "📊 Status", "callback_data": "status"}, {"text": "📂 Θέσεις", "callback_data": "positions"}],
    [{"text": "🧾 Συναλλαγές", "callback_data": "trades"}, {"text": "💰 P/L", "callback_data": "pnl"}],
    [{"text": "📈 Dashboard", "callback_data": "dashboard"}, {"text": "📘 Κανόνες", "callback_data": "rules"}],
]}


def api(method, **params):
    data = urllib.parse.urlencode(
        {k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in params.items()}).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/{method}", data, timeout=40) as r:
        return json.load(r)


def send(text, with_menu=True):
    params = {"chat_id": CHAT, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"}
    if with_menu:
        params["reply_markup"] = KEYBOARD
    api("sendMessage", **params)


def state():
    f = bot.STATE_FILE
    return json.loads(f.read_text()) if f.exists() else {}


def cmd_status():
    st, lines = state(), []
    for coin in bot.COINS:
        name = coin.split("-")[0]
        try:
            closes = bot.daily_closes(coin)
        except Exception:
            lines.append(f"⚠️ {name}: σφάλμα λήψης τιμών")
            continue
        price = closes[-1][1]
        ma = sum(c for _, c in closes[-bot.MA_DAYS:]) / bot.MA_DAYS
        dev = price / ma - 1
        pos = st.get(coin)
        if pos:
            r = price / pos["entry"] - 1
            tail = f"⏳ ανοιχτή θέση {r*100:+.1f}% · ημέρα {pos['days']}/{bot.MAX_HOLD_DAYS}"
        elif dev <= bot.ENTRY_DEV:
            tail = "🟢 στη ζώνη αγοράς"
        else:
            tail = f"{(dev - bot.ENTRY_DEV)*100:.1f} μονάδες ως το σήμα"
        lines.append(f"<b>{name}</b> {bot.usd(price)} · MA25 {bot.usd(ma)} · {dev*100:+.1f}%\n   {tail}")
    return ("📊 <b>Kotegawa (BNF) — Status</b>\n(τελευταίο κλείσιμο ημέρας)\n\n" + "\n".join(lines))


def cmd_positions():
    st = state()
    open_ = [(c, p) for c, p in st.items() if not c.startswith("_")]
    if not open_:
        return "📂 Καμία ανοιχτή θέση αυτή τη στιγμή."
    out = []
    for coin, p in open_:
        out.append(f"<b>{coin.split('-')[0]}</b> αγορά {p['entry_date']} @ {bot.usd(p['entry'])} · "
                   f"ημέρα {p['days']}/{bot.MAX_HOLD_DAYS} · stop {bot.usd(p['entry']*(1+bot.STOP_LOSS))}")
    return "📂 <b>Ανοιχτές θέσεις</b>\n" + "\n".join(out)


def cmd_trades():
    hist = state().get("_history", [])
    if not hist:
        return "🧾 Καμία συναλλαγή ακόμα."
    out = [f"{t['coin'].split('-')[0]} {t['entry_date']}→{t['exit_date']} · "
           f"{bot.usd(t['entry'])}→{bot.usd(t['exit'])} · {t['ret']*100:+.1f}%"
           for t in hist[-10:][::-1]]
    more = f"\n…και {len(hist)-10} παλαιότερες στο dashboard" if len(hist) > 10 else ""
    return "🧾 <b>Τελευταίες συναλλαγές</b>\n" + "\n".join(out) + more


def cmd_pnl():
    hist = state().get("_history", [])
    total = sum(t["ret"] for t in hist) * bot.PAPER_SIZE_USD
    wins = sum(t["ret"] > 0 for t in hist)
    sign = "+" if total >= 0 else "−"
    return (f"💰 <b>Εικονικό P/L:</b> {sign}${abs(total):,.0f}\n"
            f"Συναλλαγές: {len(hist)} · κερδοφόρες {wins}/{len(hist)}\n"
            f"(${bot.PAPER_SIZE_USD:,} ανά συναλλαγή, χωρίς πραγματικά χρήματα)")


def cmd_rules():
    return (f"📘 <b>Κανόνες Kotegawa (BNF)</b>\n"
            f"• Αγορά όταν η τιμή είναι {abs(bot.ENTRY_DEV)*100:.0f}% κάτω από τον μέσο όρο 25 ημερών\n"
            f"• Πώληση όταν επιστρέψει στο MA25, ή στο −{abs(bot.STOP_LOSS)*100:.0f}% (stop), "
            f"ή μετά από {bot.MAX_HOLD_DAYS} ημέρες\n"
            f"• Νομίσματα: {', '.join(c.split('-')[0] for c in bot.COINS)}\n"
            f"• Ημερήσια αναφορά: 00:05 UTC · μόνο paper trading")


HANDLERS = {
    "status": cmd_status, "positions": cmd_positions, "trades": cmd_trades, "pnl": cmd_pnl,
    "rules": cmd_rules,
    "dashboard": lambda: (f"📈 Dashboard (μόνο μέσω Tailscale):\n{DASHBOARD_URL}" if DASHBOARD_URL
                           else "📈 Dashboard URL not set (KOTEGAWA_DASHBOARD_URL in ops.env)."),
    "help": lambda: "🤖 <b>Kotegawa (BNF) — Μενού</b>\nΔιάλεξε από τα κουμπιά ή γράψε μια εντολή:\n"
                    + "\n".join(f"/{c} — {d}" for c, d in COMMANDS),
}
HANDLERS["start"] = HANDLERS["help"]


def handle(key):
    fn = HANDLERS.get(key)
    try:
        send(fn() if fn else "Δεν την ξέρω αυτή την εντολή. Γράψε /help για το μενού.")
    except Exception as e:
        print(f"handler {key} failed: {e}")


def poll():
    offset = json.loads(OFFSET_FILE.read_text())["offset"] if OFFSET_FILE.exists() else 0
    end = time.time() + RUN_SECONDS
    while time.time() < end:
        wait = max(1, min(25, int(end - time.time())))
        res = api("getUpdates", offset=offset, timeout=wait,
                  allowed_updates=["message", "callback_query"])
        for u in res.get("result", []):
            offset = u["update_id"] + 1
            OFFSET_FILE.write_text(json.dumps({"offset": offset}))
            if "callback_query" in u:
                cq = u["callback_query"]
                if str(cq.get("message", {}).get("chat", {}).get("id")) != CHAT:
                    continue
                api("answerCallbackQuery", callback_query_id=cq["id"])
                handle(cq.get("data", ""))
            elif "message" in u:
                m = u["message"]
                if str(m.get("chat", {}).get("id")) != CHAT:
                    continue  # ignore anyone else
                text = (m.get("text") or "").strip()
                if text.startswith("/"):
                    handle(text[1:].split()[0].split("@")[0].lower())


if __name__ == "__main__":
    if "--set-commands" in sys.argv:
        print(api("setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS]))
        print(api("setChatMenuButton", menu_button={"type": "commands"}))
    else:
        poll()
