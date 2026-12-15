"""
Kotegawa (BNF) dashboard: writes web/index.html after each bot run.
Self-contained page (inline SVG charts, no external scripts), served over Tailscale only.
"""
import html, json
from datetime import datetime, timezone
from pathlib import Path


def _usd(x):
    return f"${x:,.0f}" if x >= 100 else f"${x:,.4f}"


def _ma(vals, i, n):
    return sum(vals[i - n + 1:i + 1]) / n if i >= n - 1 else None


def _chart(name, series, ma_days, entry_dev, trades, pos):
    """SVG: price, MA25, buy line (MA25 x (1+entry_dev)), trade markers."""
    W, H, P = 760, 260, 64
    dates = [d for d, _ in series]
    px = [c for _, c in series]
    ma = [_ma(px, i, ma_days) for i in range(len(px))]
    buy = [m * (1 + entry_dev) if m else None for m in ma]
    allv = px + [v for v in ma + buy if v]
    lo, hi = min(allv) * 0.98, max(allv) * 1.02
    n = len(px)
    X = lambda i: P + (W - 2 * P) * i / max(n - 1, 1)
    Y = lambda v: H - P + 10 - (H - P - 10) * (v - lo) / (hi - lo)

    def path(vals):
        pts = [f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(vals) if v is not None]
        return "M" + " L".join(pts) if pts else ""

    grid = ""
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        y = Y(v)
        grid += (f'<line x1="{P}" x2="{W-P+10}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                 f'<text x="{P-6}" y="{y+4:.1f}" class="ax" text-anchor="end">{_usd(v)}</text>')
    for i in range(0, n, max(n // 6, 1)):
        grid += f'<text x="{X(i):.1f}" y="{H-12}" class="ax" text-anchor="middle">{dates[i][5:]}</text>'

    idx = {d: i for i, d in enumerate(dates)}
    marks = ""
    for t in trades:
        if t.get("coin") != name:
            continue
        for key, price_key, cls in (("entry_date", "entry", "mbuy"), ("exit_date", "exit", "msell")):
            i = idx.get(t.get(key))
            if i is not None:
                marks += f'<circle cx="{X(i):.1f}" cy="{Y(t[price_key]):.1f}" r="5" class="{cls}"/>'
    if pos and pos.get("entry_date") in idx:
        i = idx[pos["entry_date"]]
        marks += f'<circle cx="{X(i):.1f}" cy="{Y(pos["entry"]):.1f}" r="6" class="mbuy open"/>'

    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{name} price chart">{grid}'
            f'<path d="{path(buy)}" class="lbuy"/><path d="{path(ma)}" class="lma"/>'
            f'<path d="{path(px)}" class="lpx"/>{marks}</svg>')


def write_dashboard(base, series_by_coin, state, cfg):
    out = Path(base) / "web"
    out.mkdir(exist_ok=True)
    trades = state.get("_history", [])
    size = cfg["paper_size"]
    total = sum(t["ret"] for t in trades) * size
    wins = sum(t["ret"] > 0 for t in trades)

    cards, charts = "", ""
    for coin, series in series_by_coin.items():
        if not series:
            continue
        name = coin.split("-")[0]
        px = [c for _, c in series]
        m = _ma(px, len(px) - 1, cfg["ma_days"])
        price, dev = px[-1], px[-1] / m - 1
        pos = state.get(coin)
        to_signal = (cfg["entry_dev"] - dev) * 100
        if pos:
            r = price / pos["entry"] - 1
            status = f'<span class="pill open">Ανοιχτή θέση {r*100:+.1f}% · ημέρα {pos["days"]}/{cfg["max_hold"]}</span>'
        elif dev <= cfg["entry_dev"]:
            status = '<span class="pill buy">Σήμα αγοράς</span>'
        else:
            status = f'<span class="pill wait">Αναμονή · {abs(to_signal):.1f} μονάδες ως το σήμα</span>'
        bar = max(0, min(100, dev / cfg["entry_dev"] * 100)) if dev < 0 else 0
        cards += f'''<div class="card"><div class="cname">{name}</div>
<div class="price">{_usd(price)}</div>
<div class="row"><span>MA25</span><b>{_usd(m)}</b></div>
<div class="row"><span>Απόκλιση</span><b class="{'neg' if dev<0 else 'pos'}">{dev*100:+.1f}%</b></div>
<div class="meter" title="Πόσο κοντά στο σήμα του {cfg['entry_dev']*100:.0f}%"><div style="width:{bar:.0f}%"></div></div>
{status}</div>'''
        charts += f'<section class="panel"><h2>{name}</h2>{_chart(coin, series, cfg["ma_days"], cfg["entry_dev"], trades, pos)}</section>'

    rows = "".join(
        f'<tr><td>{html.escape(t["coin"].split("-")[0])}</td><td>{t["entry_date"]}</td><td>{_usd(t["entry"])}</td>'
        f'<td>{t["exit_date"]}</td><td>{_usd(t["exit"])}</td>'
        f'<td class="{"pos" if t["ret"]>0 else "neg"}">{t["ret"]*100:+.1f}%</td>'
        f'<td class="{"pos" if t["ret"]>0 else "neg"}">{"+" if t["ret"]>0 else "−"}${abs(t["ret"]*size):,.0f}</td></tr>'
        for t in reversed(trades)) or '<tr><td colspan="7" class="muted">Καμία συναλλαγή ακόμα</td></tr>'

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    page = f'''<!doctype html><html lang="el"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Kotegawa (BNF) Crypto</title>
<style>
:root{{--bg:#0f1115;--panel:#171a21;--line:#262b36;--tx:#e6e8ec;--mu:#8b93a3;--px:#e6e8ec;--ma:#f5b041;--buy:#3ddc97;--sell:#ff6b6b}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--tx);font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
.wrap{{max-width:1100px;margin:0 auto;padding:20px 16px 40px}}
header{{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:18px}}
h1{{font-size:22px;margin:0}}.muted{{color:var(--mu)}}.tag{{font-size:12px;border:1px solid var(--line);border-radius:999px;padding:2px 10px;color:var(--mu)}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:16px}}
.kpi,.card,.panel{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}}
.kpi b{{display:block;font-size:22px;margin-top:4px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin-bottom:16px}}
.cname{{color:var(--mu);font-weight:600;letter-spacing:.06em}}.price{{font-size:26px;font-weight:700;margin:2px 0 8px}}
.row{{display:flex;justify-content:space-between;color:var(--mu);margin:2px 0}}.row b{{color:var(--tx)}}
.meter{{height:6px;background:var(--line);border-radius:3px;margin:10px 0}}.meter div{{height:100%;background:var(--buy);border-radius:3px}}
.pill{{display:inline-block;font-size:12px;padding:3px 10px;border-radius:999px;border:1px solid var(--line)}}
.pill.buy{{color:var(--buy);border-color:var(--buy)}}.pill.open{{color:var(--ma);border-color:var(--ma)}}.pill.wait{{color:var(--mu)}}
.pos{{color:var(--buy)}}.neg{{color:var(--sell)}}
.panel{{margin-bottom:12px}}.panel h2{{font-size:15px;margin:0 0 6px;color:var(--mu)}}
svg{{width:100%;height:auto;display:block}}.grid{{stroke:var(--line);stroke-width:1}}.ax{{fill:var(--mu);font-size:11px}}
.lpx,.lma,.lbuy{{fill:none;stroke-width:2}}.lpx{{stroke:var(--px)}}.lma{{stroke:var(--ma)}}.lbuy{{stroke:var(--buy);stroke-dasharray:5 4;stroke-width:1.5}}
.mbuy{{fill:var(--buy)}}.msell{{fill:var(--sell)}}.open{{stroke:#fff;stroke-width:2}}
.legend{{display:flex;flex-wrap:wrap;gap:14px;color:var(--mu);font-size:13px;margin:0 0 12px}}
.legend i{{display:inline-block;width:18px;height:3px;vertical-align:middle;margin-right:6px}}
.tblw{{overflow-x:auto}}table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{text-align:left;padding:8px;border-bottom:1px solid var(--line);white-space:nowrap}}th{{color:var(--mu);font-weight:600}}
footer{{color:var(--mu);font-size:12px;margin-top:18px}}
</style></head><body><div class="wrap">
<header><h1>Kotegawa (BNF) Crypto</h1><span class="tag">Paper trading · χωρίς πραγματικά χρήματα</span></header>
<div class="kpis">
<div class="kpi"><span class="muted">Εικονικό P/L</span><b class="{'pos' if total>=0 else 'neg'}">{'+' if total>=0 else '−'}${abs(total):,.0f}</b></div>
<div class="kpi"><span class="muted">Συναλλαγές</span><b>{len(trades)}</b></div>
<div class="kpi"><span class="muted">Κερδοφόρες</span><b>{wins}/{len(trades)}</b></div>
<div class="kpi"><span class="muted">Ανά συναλλαγή</span><b>${size:,}</b></div>
</div>
<div class="cards">{cards}</div>
<div class="legend"><span><i style="background:var(--px)"></i>Τιμή</span><span><i style="background:var(--ma)"></i>MA25</span>
<span><i style="background:var(--buy)"></i>Γραμμή αγοράς ({cfg['entry_dev']*100:.0f}%)</span>
<span><span style="color:var(--buy)">●</span> Αγορά</span><span><span style="color:var(--sell)">●</span> Πώληση</span></div>
{charts}
<section class="panel"><h2>Ιστορικό συναλλαγών</h2><div class="tblw"><table>
<tr><th>Νόμισμα</th><th>Αγορά</th><th>Τιμή</th><th>Πώληση</th><th>Τιμή</th><th>%</th><th>P/L</th></tr>{rows}</table></div></section>
<footer>Κανόνες: αγορά όταν η τιμή είναι {abs(cfg['entry_dev'])*100:.0f}% κάτω από το MA25 · πώληση στο MA25, ή −{abs(cfg['stop'])*100:.0f}% stop, ή μετά από {cfg['max_hold']} ημέρες.<br>
Τελευταία ενημέρωση: {now}</footer>
</div></body></html>'''
    tmp = out / "index.html.tmp"
    tmp.write_text(page, encoding="utf-8")
    tmp.replace(out / "index.html")
    return out / "index.html"
