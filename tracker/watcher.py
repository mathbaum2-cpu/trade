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

from .util import ROOT, berlin, change_pct, fmt_big, fmt_change, fmt_num, fmt_pct, fmt_price, fmt_time, price_at_or_before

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


def run(cfg, points, currency, windows, now, error=None, extra=None, volume_history=None, media=None, fear_greed=None):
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
    extra = extra or {}
    # Solange der eigene Verlauf zu kurz ist, die Werte der Datenquelle verwenden
    for label, key in (("24 Std", "change_24h_pct"), ("7 Tage", "change_7d_pct")):
        if label in changes and changes[label] is None and extra.get(key) is not None:
            changes[label] = extra[key]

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
                           "text": f"{name} ist in {label} um {fmt_pct(abs(pct)).lstrip('+')} {word} (Grenze: {str(limit).replace('.', ',')} %)"})
    _log_alerts(folder, alerts, now)

    # Börse geschlossen? (nur Aktien/Indizes: Kurs seit 3 Läufen unverändert)
    if "market_open" in extra:
        closed = not extra["market_open"]
    else:
        closed = kind != "krypto" and len(points) >= 3 and len({p for _, p in points[-3:]}) == 1
    volume_note = _volume_note(extra, volume_history or [], now)

    # Eigene Regeln
    ctx = {"price": price, "changes": changes, "day_high": day_high, "day_low": day_low,
           "history": points, "name": name, "symbol": cfg["symbol"], "extra": extra}
    rule_notes = []
    try:
        check = _load_rules(folder)
        if check:
            rule_notes = check(ctx) or []
    except Exception as e:
        rule_notes = [f"⚠️ Fehler in rules.py: {e}"]

    trend_basis = dict(changes)
    if trend_basis.get("24 Std") is None and extra.get("change_day_pct") is not None:
        trend_basis["24 Std"] = extra["change_day_pct"]
    trend = _trend(trend_basis, alerts_cfg.get("move_24h_pct", 2.0) / 4)
    p = lambda v: fmt_price(v, currency, kind)

    short = _short_summary(cfg, price, currency, changes, extra, closed, volume_note, alerts, rule_notes,
                           _media_sentence(media, fear_greed))
    lines += [
        f"Stand: **{fmt_time(now)} Uhr** (deutsche Zeit)",
        "",
        "## Kurz gesagt",
        "",
        short,
        "",
        f"## Aktueller Kurs: {p(price)}",
        "",
        f"- **Trend:** {trend}",
    ]
    if extra.get("high_24h") is not None:
        lines.append(f"- **Letzte 24 Std:** Hoch {p(extra['high_24h'])} · Tief {p(extra['low_24h'])}")
    elif extra.get("day_high") is not None:
        lines.append(f"- **Heute:** Hoch {p(extra['day_high'])} · Tief {p(extra['day_low'])}")
    else:
        lines.append(f"- **Heute:** Hoch {p(day_high)} · Tief {p(day_low)}")
    if kind != "krypto":
        lines.append("- **Börse:** " + ("geschlossen" if closed else "geöffnet"))
    lines += ["", "## Veränderung", "", "| Zeitraum | Veränderung |", "|---|---:|"]
    lines += [f"| {label} | {fmt_change(pct)} |" for label, pct in changes.items()]
    lines.append("")

    factors = _factor_lines(extra, currency, kind, volume_note)
    if factors:
        lines += ["## Markt & Faktoren", "", *factors, ""]

    if media or fear_greed:
        lines += ["## Medien", ""]
        if fear_greed:
            lines.append(f"- **Krypto-Stimmung (Fear & Greed):** {fear_greed['wert']}/100 – {fear_greed['stimmung']}")
        if media:
            lines.append(f"- **Meldungen 24 Std:** {media['anzahl']} ({media['positiv']} positiv, {media['negativ']} negativ) – {media['tendenz']}")
            if media.get("kategorien"):
                lines.append("- **Kategorien:** " + ", ".join(f"{k} ({v})" for k, v in media["kategorien"].items()))
            if media.get("personen"):
                lines.append("- **Wichtige Personen:** " + ", ".join(f"{k} ({v})" for k, v in media["personen"].items()))
            for h in media.get("schlagzeilen", [])[:3]:
                icon = {"positiv": "🟢", "negativ": "🔴"}.get(h["stimmung"], "⚪")
                lines.append(f"  - {icon} [{h['titel']}]({h['link']}) – _{h['quelle']}_")
        lines += ["- _Mehr im [Media Watcher](../../media/REPORT.md)._", ""]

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
    snapshot = {"name": name, "symbol": cfg["symbol"], "type": kind, "timestamp": now.isoformat(),
                "price": price, "currency": currency, "summary": short, "trend": trend,
                "changes_pct": changes, "market_open": not closed if kind != "krypto" else None,
                "factors": extra, "alerts": [a["text"] for a in alerts], "rules": rule_notes,
                "media": media, "fear_greed": fear_greed}
    (folder / "snapshot.json").write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"cfg": cfg, "price": price, "currency": currency, "changes": changes,
            "alerts": alerts, "trend": trend, "closed": closed}


def _volume_note(extra, volume_history, now):
    """Vergleicht das aktuelle Volumen mit dem Üblichen. Gibt (prozent, text) oder None zurück."""
    if extra.get("volume_day") and extra.get("volume_avg_1mo"):
        pct = change_pct(extra["volume_avg_1mo"], extra["volume_day"])
        basis = "Monatsschnitt"
    elif extra.get("volume_24h"):
        week = [v for t, v in volume_history[:-1] if now - t <= timedelta(days=7)]
        if len(week) < 4:
            return None
        pct = change_pct(sum(week) / len(week), extra["volume_24h"])
        basis = "Schnitt der letzten Tage"
    else:
        return None
    if pct is None:
        return None
    if pct > 30:
        word = "deutlich höher als üblich"
    elif pct > 10:
        word = "etwas höher als üblich"
    elif pct < -30:
        word = "deutlich niedriger als üblich"
    elif pct < -10:
        word = "etwas niedriger als üblich"
    else:
        word = "im üblichen Bereich"
    return pct, f"{word} ({fmt_pct(pct)} ggü. {basis})"


def _factor_lines(extra, currency, kind, volume_note):
    if not extra:
        return []
    out = []
    p = lambda v: fmt_price(v, currency, kind)
    if extra.get("volume_24h") is not None:
        out.append(f"- **Handelsvolumen 24 Std:** {fmt_big(extra['volume_24h'], currency)}")
    if extra.get("volume_day") is not None:
        out.append(f"- **Handelsvolumen heute:** {fmt_big(extra['volume_day'])} Stück"
                   + (f" (Monatsschnitt {fmt_big(extra['volume_avg_1mo'])})" if extra.get("volume_avg_1mo") else ""))
    if volume_note:
        out.append(f"- **Volumen ist** {volume_note[1]}")
    if extra.get("market_cap") is not None:
        rank = f" (Platz {extra['market_cap_rank']})" if extra.get("market_cap_rank") else ""
        out.append(f"- **Marktwert:** {fmt_big(extra['market_cap'], currency)}{rank}")
    if extra.get("ath") is not None:
        out.append(f"- **Allzeithoch:** {p(extra['ath'])}"
                   + (f" – aktuell {fmt_pct(extra['ath_change_pct'])} davon entfernt" if extra.get("ath_change_pct") is not None else ""))
    if extra.get("high_52w") is not None:
        out.append(f"- **52 Wochen:** Hoch {p(extra['high_52w'])} · Tief {p(extra['low_52w'])}")
    for key, label in (("change_day_pct", "Heute (ggü. Vortag)"), ("change_5d_pct", "5 Handelstage"),
                       ("change_1mo_pct", "1 Monat"), ("change_30d_pct", "30 Tage")):
        if extra.get(key) is not None:
            out.append(f"- **{label}:** {fmt_change(extra[key])}")
    return out


def _short_summary(cfg, price, currency, changes, extra, closed, volume_note, alerts, rule_notes, media_txt=""):
    """Zwei bis vier Sätze zum Vorlesen."""
    name, kind = cfg["name"], cfg.get("type")
    der = "Der " if kind == "index" else ""
    if kind == "index":
        price_txt = f"{fmt_num(price)} Punkten"
    else:
        price_txt = fmt_price(price, currency, kind)
    s = [f"{der}{name} steht bei {price_txt}."]

    def move(pct):
        if pct is None:
            return None
        if abs(pct) < 0.05:
            return "fast gleich geblieben"
        return f"{'gestiegen' if pct > 0 else 'gefallen'} um {fmt_pct(abs(pct)).lstrip('+')}"

    if kind == "krypto":
        parts = []
        if move(changes.get("24 Std")):
            parts.append(f"in den letzten 24 Stunden {move(changes['24 Std'])}")
        if move(changes.get("7 Tage")):
            parts.append(f"über 7 Tage {move(changes['7 Tage'])}")
        if parts:
            s.append("Der Kurs ist " + " und ".join(parts) + ".")
    else:
        if move(extra.get("change_day_pct")):
            s.append(f"Gegenüber dem Vortag ist {'er' if kind == 'index' else 'sie'} {move(extra['change_day_pct'])}"
                     + (f", über einen Monat {move(extra['change_1mo_pct'])}." if move(extra.get('change_1mo_pct')) else "."))
        s.append("Die Börse ist gerade geschlossen." if closed else "Die Börse ist gerade geöffnet.")
    if volume_note:
        s.append(f"Das Handelsvolumen ist {volume_note[1].split(' (')[0]}.")
    if extra.get("ath_change_pct") is not None and extra["ath_change_pct"] < -1:
        s.append(f"Der Kurs liegt {fmt_pct(-extra['ath_change_pct']).lstrip('+')} unter dem Allzeithoch.")
    elif extra.get("high_52w"):
        gap = change_pct(price, extra["high_52w"])  # wie viel % bis zum Hoch
        if gap is not None and gap > 1:
            s.append(f"Bis zum 52-Wochen-Hoch fehlen {fmt_pct(gap).lstrip('+')}.")
        elif gap is not None:
            s.append("Der Kurs ist nah am 52-Wochen-Hoch.")
    if media_txt:
        s.append(media_txt)
    if alerts:
        s.append("Achtung: " + "; ".join(a["text"] for a in alerts) + ".")
    else:
        s.append("Keine auffälligen Bewegungen.")
    s += [str(n) for n in rule_notes]
    return " ".join(s)


def _media_sentence(media, fear_greed):
    parts = []
    if media and media.get("anzahl"):
        parts.append(f"In den Medien gab es in den letzten 24 Stunden {media['anzahl']} {'Meldung' if media['anzahl'] == 1 else 'Meldungen'}, {media['tendenz']}.")
    if media and media.get("personen"):
        top = list(media["personen"])[:2]
        parts.append("Besonders im Gespräch: " + " und ".join(n.split(" (")[0] for n in top) + ".")
    if fear_greed:
        parts.append(f"Die Stimmung im Kryptomarkt steht auf {fear_greed['stimmung']} ({fear_greed['wert']} von 100).")
    return " ".join(parts)
