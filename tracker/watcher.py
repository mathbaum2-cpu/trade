"""Ein Watcher beobachtet genau ein Asset (Coin, Aktie, Index).

Jeder Ordner in watchers/ ist ein Watcher:
  watcher.json  – was beobachtet wird und ab wann gewarnt wird
  rules.py      – eigene Regeln / Faktoren (optional)
  REPORT.md     – der Bericht, wird bei jedem Lauf neu geschrieben
  alerts.csv    – Liste aller bisherigen Warnungen
"""
import csv
import importlib.util
import json
from datetime import datetime, timedelta
from pathlib import Path

from .util import ROOT, berlin, change_pct, fmt_change, fmt_pct, fmt_price, fmt_time, price_at_or_before

WATCHERS = ROOT / "watchers"
TOLERANCE = timedelta(minutes=5)  # GitHub startet Läufe oft etwas später
ALERT_WINDOWS = {"move_15min_pct": ("15 Min", 15), "move_1h_pct": ("1 Std", 60), "move_24h_pct": ("24 Std", 1440)}


def discover():
    """Findet alle Watcher-Ordner. Neuer Watcher = neuer Ordner mit watcher.json."""
    watchers = []
    for cfg_file in sorted(WATCHERS.glob("*/watcher.json")):
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        cfg["folder"] = cfg_file.parent
        watchers.append(cfg)
    return watchers


def _load_rules(folder):
    path = folder / "rules.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(f"rules_{folder.name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "check", None)


def _trend(changes, threshold):
    pct = changes.get("24 Std")
    basis = "24 Std"
    if pct is None:
        pct, basis = changes.get("1 Std"), "1 Std"
    if pct is None:
        return "noch zu wenig Daten"
    if pct > threshold:
        return f"📈 aufwärts ({basis}: {fmt_pct(pct)})"
    if pct < -threshold:
        return f"📉 abwärts ({basis}: {fmt_pct(pct)})"
    return f"➡️ seitwärts ({basis}: {fmt_pct(pct)})"


def _log_alerts(folder, alerts, now):
    """Schreibt neue Warnungen in alerts.csv – dieselbe Warnung höchstens einmal pro Zeitraum."""
    path = folder / "alerts.csv"
    last = {}
    if path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                last[row["window"]] = datetime.fromisoformat(row["timestamp"])
    new_file = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["timestamp", "window", "change_pct", "price", "text"])
        if new_file:
            w.writeheader()
        for a in alerts:
            prev = last.get(a["window"])
            if prev and now - prev < timedelta(minutes=a["minutes"]):
                continue
            w.writerow({"timestamp": now.isoformat(timespec="seconds"), "window": a["window"],
                        "change_pct": round(a["pct"], 3), "price": round(a["price"], 6), "text": a["text"]})


def _recent_alerts(folder, n=5):
    path = folder / "alerts.csv"
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows[-n:][::-1]


def run(cfg, points, currency, windows, now, error=None):
    """Wertet ein Asset aus, schreibt REPORT.md und gibt eine Kurzinfo für die Übersicht zurück."""
    folder, name, kind = cfg["folder"], cfg["name"], cfg.get("type")
    alerts_cfg = cfg.get("alerts", {})
    lines = [f"# 👁️ Watcher: {name} ({cfg['symbol']})", ""]

    if not points:
        lines += ["Noch keine Daten.", ""]
        (folder / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
        return {"cfg": cfg, "status": "keine Daten"}

    last_t, price = points[-1]
    changes = {}
    for label, minutes in windows.items():
        old = price_at_or_before(points[:-1], last_t - timedelta(minutes=minutes) + TOLERANCE)
        changes[label] = change_pct(old, price)

    # Tageshoch / -tief (deutscher Kalendertag)
    today = last_t.astimezone(berlin()).date()
    today_prices = [p for t, p in points if t.astimezone(berlin()).date() == today]
    day_high, day_low = max(today_prices), min(today_prices)

    # Warnungen
    alerts = []
    for key, (label, minutes) in ALERT_WINDOWS.items():
        limit = alerts_cfg.get(key)
        pct = changes.get(label)
        if label not in changes:
            old = price_at_or_before(points[:-1], last_t - timedelta(minutes=minutes) + TOLERANCE)
            pct = change_pct(old, price)
        if limit is not None and pct is not None and abs(pct) >= limit:
            word = "gestiegen" if pct > 0 else "gefallen"
            alerts.append({"window": label, "minutes": minutes, "pct": pct, "price": price,
                           "text": f"{name} ist in {label} um {fmt_pct(pct)} {word} (Grenze: {str(limit).replace('.', ',')} %)"})
    _log_alerts(folder, alerts, now)

    # Börse geschlossen? (nur Aktien/Indizes: Kurs seit 3 Läufen unverändert)
    closed = kind != "krypto" and len(points) >= 3 and len({p for _, p in points[-3:]}) == 1

    # Eigene Regeln
    ctx = {"price": price, "changes": changes, "day_high": day_high, "day_low": day_low,
           "history": points, "name": name, "symbol": cfg["symbol"]}
    rule_notes = []
    try:
        check = _load_rules(folder)
        if check:
            rule_notes = check(ctx) or []
    except Exception as e:
        rule_notes = [f"⚠️ Fehler in rules.py: {e}"]

    trend = _trend(changes, alerts_cfg.get("move_24h_pct", 2.0) / 4)
    p = lambda v: fmt_price(v, currency, kind)

    lines += [
        f"Stand: **{fmt_time(now)} Uhr** (deutsche Zeit)",
        "",
        f"## Aktueller Kurs: {p(price)}",
        "",
        f"- **Trend:** {trend}",
        f"- **Heute:** Hoch {p(day_high)} · Tief {p(day_low)}",
    ]
    if closed:
        lines.append("- **Börse:** vermutlich geschlossen (Kurs unverändert)")
    lines += ["", "## Veränderung", "", "| Zeitraum | Veränderung |", "|---|---:|"]
    lines += [f"| {label} | {fmt_change(pct)} |" for label, pct in changes.items()]
    lines.append("")

    lines += ["## Warnungen", ""]
    if alerts:
        lines += [f"- ⚠️ {a['text']}" for a in alerts]
    else:
        lines.append("- ✅ Keine auffälligen Bewegungen.")
    grenzen = ", ".join(f"{ALERT_WINDOWS[k][0]}: {str(v).replace('.', ',')} %" for k, v in alerts_cfg.items() if k in ALERT_WINDOWS)
    if grenzen:
        lines.append(f"- _Grenzen ({grenzen}) einstellbar in `watcher.json`._")
    lines.append("")

    if rule_notes:
        lines += ["## Eigene Regeln", "", *[f"- {n}" for n in rule_notes], ""]

    recent = _recent_alerts(folder)
    if recent:
        lines += ["## Letzte Warnungen", ""]
        lines += [f"- {fmt_time(datetime.fromisoformat(r['timestamp']))}: {r['text']}" for r in recent]
        lines.append("")

    if error:
        lines += [f"⚠️ Letzter Abruf fehlgeschlagen: {error}", ""]

    (folder / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    return {"cfg": cfg, "price": price, "currency": currency, "changes": changes,
            "alerts": alerts, "trend": trend, "closed": closed}
