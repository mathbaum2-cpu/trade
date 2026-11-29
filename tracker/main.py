"""Holt die aktuellen Kurse, speichert sie in data/prices.csv
und schreibt eine Zusammenfassung nach SUMMARY.md.

Aufruf:  python -m tracker.main
"""
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .sources import SOURCES

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config.json"
PRICES = ROOT / "data" / "prices.csv"
LATEST = ROOT / "data" / "latest.json"
SUMMARY = ROOT / "SUMMARY.md"
FIELDS = ["timestamp", "symbol", "name", "price", "currency", "source"]


def load_config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def fetch_all(config):
    """Fragt jede Quelle einmal ab. Fällt eine Quelle aus, laufen die anderen weiter."""
    by_source = defaultdict(list)
    for asset in config["assets"]:
        by_source[asset["source"]].append(asset)

    prices, errors = {}, []
    for source, assets in by_source.items():
        if source not in SOURCES:
            errors.append(f"Unbekannte Quelle '{source}'")
            continue
        try:
            prices.update(SOURCES[source](assets, config.get("currency", "eur")))
        except Exception as e:
            errors.append(f"{source}: {e}")
    return prices, errors


def append_history(config, prices, now):
    PRICES.parent.mkdir(parents=True, exist_ok=True)
    new_file = not PRICES.exists()
    with open(PRICES, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for asset in config["assets"]:
            p = prices.get(asset["symbol"])
            if p:
                writer.writerow({
                    "timestamp": now.isoformat(timespec="seconds"),
                    "symbol": asset["symbol"],
                    "name": asset["name"],
                    "price": p["price"],
                    "currency": p["currency"],
                    "source": asset["source"],
                })


def load_history():
    history = defaultdict(list)  # symbol -> [(zeit, preis), ...] chronologisch
    if not PRICES.exists():
        return history
    with open(PRICES, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            history[row["symbol"]].append((datetime.fromisoformat(row["timestamp"]), float(row["price"])))
    return history


def price_at_or_before(points, when):
    """Letzter bekannter Preis zum Zeitpunkt 'when' (oder None, falls zu wenig Daten)."""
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


def fmt_change(pct):
    if pct is None:
        return "–"
    arrow = "🟢 ▲" if pct > 0 else ("🔴 ▼" if pct < 0 else "⚪ ■")
    return f"{arrow} {pct:+.2f} %".replace(".", ",")


def fmt_pct(pct):
    return f"{pct:+.2f} %".replace(".", ",")


def fmt_price(value, currency):
    s = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    symbol = {"EUR": "€", "USD": "$"}.get(currency.upper(), currency.upper())
    return f"{s} {symbol}"


def build_summary(config, history, now, errors):
    windows = config.get("summary_windows", {"15 Min": 15, "1 Std": 60, "24 Std": 1440})
    # Toleranz: GitHub startet die Läufe oft ein paar Minuten zu spät.
    tolerance = timedelta(minutes=5)

    header = "| Asset | Kurs | " + " | ".join(windows) + " |"
    sep = "|---|---:|" + "---:|" * len(windows)
    rows, movers = [], []
    for asset in config["assets"]:
        points = history.get(asset["symbol"], [])
        if not points:
            rows.append(f"| {asset['name']} ({asset['symbol']}) | keine Daten | " + " | ".join("–" for _ in windows) + " |")
            continue
        last_t, last_p = points[-1]
        cells = []
        for label, minutes in windows.items():
            old = price_at_or_before(points[:-1], last_t - timedelta(minutes=minutes) + tolerance)
            pct = change_pct(old, last_p)
            cells.append(fmt_change(pct))
            if label == list(windows)[0] and pct is not None:
                movers.append((pct, asset))
        rows.append(f"| {asset['name']} ({asset['symbol']}) | {fmt_price(last_p, _currency_of(asset['symbol']))} | " + " | ".join(cells) + " |")

    lines = [
        "# 📈 Kurs-Zusammenfassung",
        "",
        f"Stand: **{now.astimezone(_berlin()).strftime('%d.%m.%Y %H:%M')} Uhr** (deutsche Zeit)",
        "",
        header,
        sep,
        *rows,
        "",
    ]
    if movers:
        movers.sort(key=lambda m: m[0])
        down, up = movers[0], movers[-1]
        first = list(windows)[0]
        lines.append(f"**Seit dem letzten Lauf ({first}):** "
                     f"am stärksten gestiegen: {up[1]['name']} ({fmt_pct(up[0])}), "
                     f"am stärksten gefallen: {down[1]['name']} ({fmt_pct(down[0])}).")
        lines.append("")
    lines.append("_– bedeutet: noch nicht genug Verlauf für diesen Zeitraum._  ")
    lines.append("_Aktienkurse ändern sich nur, wenn die Börse geöffnet ist._")
    if errors:
        lines += ["", "⚠️ Probleme beim letzten Abruf:", *[f"- {e}" for e in errors]]
    lines.append("")
    return "\n".join(lines)


_CURRENCIES = {}


def _currency_of(symbol):
    return _CURRENCIES.get(symbol, "EUR")


def _berlin():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Europe/Berlin")
    except Exception:
        return timezone.utc


def load_currencies():
    if not PRICES.exists():
        return
    with open(PRICES, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            _CURRENCIES[row["symbol"]] = row["currency"]


def main():
    config = load_config()
    now = datetime.now(timezone.utc).replace(microsecond=0)

    prices, errors = fetch_all(config)
    for e in errors:
        print("WARNUNG:", e, file=sys.stderr)
    if not prices:
        print("Keine Kurse erhalten – nichts gespeichert.", file=sys.stderr)
        return 1

    append_history(config, prices, now)
    LATEST.write_text(json.dumps({"timestamp": now.isoformat(), "prices": prices}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    load_currencies()
    summary = build_summary(config, load_history(), now, errors)
    SUMMARY.write_text(summary, encoding="utf-8")
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
