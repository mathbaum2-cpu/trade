"""Kleine Helfer: Verlauf lesen, Veränderungen berechnen, Zahlen hübsch anzeigen."""
import csv
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRICES = ROOT / "data" / "prices.csv"


def berlin():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Europe/Berlin")
    except Exception:
        return timezone.utc


def load_history():
    """symbol -> [(zeit, preis), ...] (älteste zuerst) und symbol -> währung."""
    history, currencies = defaultdict(list), {}
    if not PRICES.exists():
        return history, currencies
    with open(PRICES, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            history[row["symbol"]].append((datetime.fromisoformat(row["timestamp"]), float(row["price"])))
            currencies[row["symbol"]] = row["currency"]
    return history, currencies


def price_at_or_before(points, when):
    best = None
    for t, p in points:
        if t <= when:
            best = p
        else:
            break
    return best


def change_pct(old, new):
    if old in (None, 0):
        return None
    return (new - old) / old * 100


def fmt_pct(pct):
    return f"{pct:+.2f} %".replace(".", ",")


def fmt_change(pct):
    if pct is None:
        return "–"
    arrow = "🟢 ▲" if pct > 0 else ("🔴 ▼" if pct < 0 else "⚪ ■")
    return f"{arrow} {fmt_pct(pct)}"


def fmt_price(value, currency, kind=None):
    s = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if kind == "index":
        return f"{s} Pkt"
    symbol = {"EUR": "€", "USD": "$"}.get(currency.upper(), currency.upper())
    return f"{s} {symbol}"


def fmt_time(t):
    return t.astimezone(berlin()).strftime("%d.%m.%Y %H:%M")


EXTRAS = ROOT / "data" / "extras.csv"


def fmt_big(value, currency=None):
    """Große Zahlen lesbar: 32.100.000.000 -> '32,1 Mrd.'"""
    if value is None:
        return "–"
    for limit, word in ((1e12, "Bio."), (1e9, "Mrd."), (1e6, "Mio."), (1e3, "Tsd.")):
        if abs(value) >= limit:
            s = f"{value / limit:.1f}".replace(".", ",") + f" {word}"
            break
    else:
        s = f"{value:.0f}"
    if currency:
        s += " " + {"EUR": "€", "USD": "$"}.get(currency.upper(), currency.upper())
    return s


def fmt_num(value, decimals=0):
    s = f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s


def append_extras(now, prices):
    """Speichert zusätzliche Faktoren (Volumen usw.) im Format zeit,symbol,faktor,wert."""
    new_file = not EXTRAS.exists()
    with open(EXTRAS, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["timestamp", "symbol", "key", "value"])
        for symbol, p in prices.items():
            for key, value in (p.get("extra") or {}).items():
                if value is not None and not isinstance(value, bool):
                    w.writerow([now.isoformat(timespec="seconds"), symbol, key, value])


def load_extras_history(key):
    """symbol -> [(zeit, wert), ...] für einen Faktor, z.B. 'volume_24h'."""
    out = defaultdict(list)
    if not EXTRAS.exists():
        return out
    with open(EXTRAS, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["key"] == key:
                out[row["symbol"]].append((datetime.fromisoformat(row["timestamp"]), float(row["value"])))
    return out
