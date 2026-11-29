"""Holt die aktuellen Kurse für alle Watcher, speichert sie in data/prices.csv,
lässt jeden Watcher seinen Bericht schreiben und erstellt die Übersicht SUMMARY.md.

Aufruf:  python -m tracker.main
"""
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone

from . import media, watcher
from .sources import SOURCES
from .util import PRICES, ROOT, append_extras, fmt_change, fmt_pct, fmt_price, fmt_time, load_extras_history, load_history

CONFIG = ROOT / "config.json"
LATEST = ROOT / "data" / "latest.json"
SUMMARY = ROOT / "SUMMARY.md"
FIELDS = ["timestamp", "symbol", "name", "price", "currency", "source"]
DEFAULT_WINDOWS = {"15 Min": 15, "1 Std": 60, "24 Std": 1440, "7 Tage": 10080}


def fetch_all(assets, currency):
    """Fragt jede Quelle einmal ab. Fällt eine Quelle aus, laufen die anderen weiter."""
    by_source = defaultdict(list)
    for a in assets:
        by_source[a["source"]].append(a)
    prices, errors = {}, {}
    for source, group in by_source.items():
        try:
            if source not in SOURCES:
                raise ValueError(f"unbekannte Quelle '{source}'")
            prices.update(SOURCES[source](group, currency))
        except Exception as e:
            for a in group:
                errors[a["symbol"]] = f"{source}: {e}"
    return prices, errors


def append_history(assets, prices, now):
    PRICES.parent.mkdir(parents=True, exist_ok=True)
    new_file = not PRICES.exists()
    with open(PRICES, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for a in assets:
            p = prices.get(a["symbol"])
            if p:
                writer.writerow({"timestamp": now.isoformat(timespec="seconds"), "symbol": a["symbol"],
                                 "name": a["name"], "price": p["price"], "currency": p["currency"],
                                 "source": a["source"]})


def build_summary(results, windows, now, media_snap=None):
    lines = [
        "# 📈 Kurs-Übersicht",
        "",
        f"Stand: **{fmt_time(now)} Uhr** (deutsche Zeit)",
        "",
        "| Watcher | Kurs | " + " | ".join(windows) + " | Trend |",
        "|---|---:|" + "---:|" * len(windows) + "---|",
    ]
    movers, all_alerts = [], []
    for r in results:
        cfg = r["cfg"]
        link = f"[{cfg['name']}](watchers/{cfg['folder'].name}/REPORT.md)"
        if "price" not in r:
            lines.append(f"| {link} | keine Daten |" + " – |" * len(windows) + " – |")
            continue
        cells = " | ".join(fmt_change(r["changes"].get(l)) for l in windows)
        lines.append(f"| {link} | {fmt_price(r['price'], r['currency'], cfg.get('type'))} | {cells} | {r['trend']} |")
        first = r["changes"].get(list(windows)[0])
        if first is not None and not r["closed"]:
            movers.append((first, cfg["name"]))
        all_alerts += r["alerts"]
    lines.append("")

    if movers:
        movers.sort()
        parts = []
        if movers[-1][0] > 0:
            parts.append(f"am stärksten gestiegen: {movers[-1][1]} ({fmt_pct(movers[-1][0])})")
        if movers[0][0] < 0:
            parts.append(f"am stärksten gefallen: {movers[0][1]} ({fmt_pct(movers[0][0])})")
        if parts:
            lines += ["**Seit dem letzten Lauf:** " + ", ".join(parts) + ".", ""]
    lines += ["## Warnungen", ""]
    lines += [f"- ⚠️ {a['text']}" for a in all_alerts] or ["- ✅ Keine auffälligen Bewegungen."]
    if media_snap:
        lines += ["", "## [Medien](media/REPORT.md)", ""]
        fng = media_snap.get("fear_greed")
        if fng:
            lines.append(f"- Krypto-Stimmung (Fear & Greed): **{fng['wert']}/100 – {fng['stimmung']}**")
        for sym, a in (media_snap.get("assets") or {}).items():
            lines.append(f"- {media.NAMES.get(sym, sym)}: {a['anzahl']} {'Meldung' if a['anzahl'] == 1 else 'Meldungen'} in 24 Std, {a['tendenz']}")
    lines += ["", "_Details zu jedem Asset: auf den Namen in der Tabelle klicken._  ",
              "_– bedeutet: noch nicht genug Verlauf für diesen Zeitraum._", ""]
    return "\n".join(lines)


def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    windows = config.get("summary_windows", DEFAULT_WINDOWS)
    now = datetime.now(timezone.utc).replace(microsecond=0)

    watchers = watcher.discover()
    if not watchers:
        print("Keine Watcher gefunden (Ordner watchers/*/watcher.json).", file=sys.stderr)
        return 1

    prices, errors = fetch_all(watchers, config.get("currency", "eur"))
    for sym, e in errors.items():
        print(f"WARNUNG {sym}: {e}", file=sys.stderr)
    if not prices:
        print("Keine Kurse erhalten – nichts gespeichert.", file=sys.stderr)
        return 1

    append_history(watchers, prices, now)
    append_extras(now, prices)
    LATEST.write_text(json.dumps({"timestamp": now.isoformat(), "prices": prices}, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")

    history, currencies = load_history()
    volumes = load_extras_history("volume_24h")
    media_snap = media.load_snapshot()
    results = [watcher.run(w, history.get(w["symbol"], []), currencies.get(w["symbol"], "EUR"),
                           windows, now, errors.get(w["symbol"]),
                           extra=(prices.get(w["symbol"]) or {}).get("extra") or {},
                           volume_history=volumes.get(w["symbol"], []),
                           media=(media_snap.get("assets") or {}).get(w["symbol"]),
                           fear_greed=media_snap.get("fear_greed") if w.get("type") == "krypto" else None)
               for w in watchers]
    summary = build_summary(results, windows, now, media_snap)
    SUMMARY.write_text(summary, encoding="utf-8")
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
