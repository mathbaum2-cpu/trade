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
