"""Media Watcher: liest Nachrichten für den ganzen Markt und markiert sie.

Jede Nachricht bekommt:
  - assets:     wen betrifft sie? (BTC, SOL, SPX, MARKT = allgemeiner Markt)
  - stimmung:   positiv / negativ / neutral (einfache Stichwort-Suche)
  - kategorien: aus media/config.json -> "categories" (später erweiterbar)
  - personen:   wichtige Personen (Musk, Trump, CEOs ...) aus "people"

Ergebnisse:
  data/news.csv          alle Nachrichten (jede nur einmal)
  media/REPORT.md        Bericht über die Marktstimmung
  media/snapshot.json    dasselbe maschinenlesbar (für Watcher und Claude)

Aufruf:  python -m tracker.media
"""
import csv
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from .http import USER_AGENT, get_json
from .util import ROOT, fmt_time

MEDIA = ROOT / "media"
CONFIG = MEDIA / "config.json"
NEWS = ROOT / "data" / "news.csv"
FIELDS = ["first_seen", "published", "source", "title", "link", "assets", "stimmung", "score", "kategorien", "personen"]
FNG_URL = "https://api.alternative.me/fng/?limit=8"
FNG_DE = {"Extreme Fear": "extreme Angst", "Fear": "Angst", "Neutral": "neutral",
          "Greed": "Gier", "Extreme Greed": "extreme Gier"}
MAX_AGE = timedelta(hours=48)  # ältere Meldungen werden ignoriert


# ---------- Abrufen ----------

def _get_xml(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return ET.fromstring(resp.read())


def _parse_date(text):
    if not text:
        return None
    try:
        d = parsedate_to_datetime(text)
    except Exception:
        try:
            d = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except Exception:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def fetch_feed(feed):
    """Liest einen RSS- oder Atom-Feed. Gibt Liste von dicts zurück."""
    root = _get_xml(feed["url"])
    items = []
    for it in root.iter("item"):  # RSS
        title = (it.findtext("title") or "").strip()
        source = (it.findtext("source") or "").strip() or feed["name"]
        if " - " in title and it.find("source") is not None:  # Google News: "Titel - Quelle"
            title = title.rsplit(" - ", 1)[0]
        items.append({"title": title, "link": (it.findtext("link") or "").strip(),
                      "published": _parse_date(it.findtext("pubDate")), "source": source})
    ns = "{http://www.w3.org/2005/Atom}"
    for it in root.iter(f"{ns}entry"):  # Atom
        link = it.find(f"{ns}link")
        items.append({"title": (it.findtext(f"{ns}title") or "").strip(),
                      "link": link.get("href", "") if link is not None else "",
                      "published": _parse_date(it.findtext(f"{ns}updated") or it.findtext(f"{ns}published")),
                      "source": feed["name"]})
    return [i for i in items if i["title"]]


def fetch_fear_greed():
    data = get_json(FNG_URL)["data"]
    now = data[0]
    return {"wert": int(now["value"]), "stimmung": FNG_DE.get(now["value_classification"], now["value_classification"]),
            "vor_einer_woche": int(data[-1]["value"]) if len(data) > 1 else None}


# ---------- Markieren ----------

def _matcher(words):
    return re.compile(r"(?<![\w])(?:" + "|".join(re.escape(w.strip()) for w in words) + ")", re.IGNORECASE)


def classify(title, config):
    text = f" {title.lower()} "
    assets = [sym for sym, words in config["assets"].items() if any(w in text for w in words)]
    pos = len(_matcher(config["words"]["positiv"]).findall(text))
    neg = len(_matcher(config["words"]["negativ"]).findall(text))
    score = pos - neg
    stimmung = "positiv" if score > 0 else ("negativ" if score < 0 else "neutral")
    kategorien = [name for name, words in config.get("categories", {}).items()
                  if not name.startswith("_") and any(w in text for w in words)]
    personen = [name for name, words in config.get("people", {}).items()
                if not name.startswith("_") and any(w in text for w in words)]
    if personen and not assets:
        assets = ["MARKT"]  # Aussage einer wichtigen Person ohne konkretes Asset = allgemeiner Markt
    return assets, stimmung, score, kategorien, personen


def _norm(title):
    return re.sub(r"\W+", " ", title.lower()).strip()


# ---------- Speichern ----------

def load_news():
    if not NEWS.exists():
        return []
    with open(NEWS, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = reader.fieldnames or []
    if header != FIELDS:  # neue Spalte dazugekommen -> Datei einmal umschreiben
        with open(NEWS, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows({k: r.get(k) or "" for k in FIELDS} for r in rows)
        rows = [{k: r.get(k) or "" for k in FIELDS} for r in rows]
    return rows


def append_news(rows):
    new_file = not NEWS.exists()
    NEWS.parent.mkdir(parents=True, exist_ok=True)
    with open(NEWS, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        w.writerows(rows)


def recent_news(hours=24, asset=None, now=None):
    """Nachrichten der letzten Stunden, optional nur für ein Asset (MARKT zählt für alle)."""
    now = now or datetime.now(timezone.utc)
    out = []
    for r in load_news():
        t = datetime.fromisoformat(r["published"] or r["first_seen"])
        if now - t > timedelta(hours=hours):
            continue
        tags = r["assets"].split("|") if r["assets"] else []
        if asset and asset not in tags:
            continue
        out.append(r)
    return sorted(out, key=lambda r: r["published"] or r["first_seen"], reverse=True)


def mood_of(rows):
    c = Counter(r["stimmung"] for r in rows)
    pos, neg = c.get("positiv", 0), c.get("negativ", 0)
    if not rows:
        label = "keine Meldungen"
    elif pos > neg * 1.5 and pos >= 2:
        label = "eher positiv"
    elif neg > pos * 1.5 and neg >= 2:
        label = "eher negativ"
    else:
        label = "gemischt"
    return {"anzahl": len(rows), "positiv": pos, "negativ": neg, "neutral": c.get("neutral", 0), "tendenz": label}


def load_snapshot():
    path = MEDIA / "snapshot.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


# ---------- Hauptablauf ----------

def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc).replace(microsecond=0)
    known = load_news()
    seen_links = {r["link"] for r in known}
    seen_titles = {_norm(r["title"]) for r in known}

    new_rows, errors = [], []
    for feed in config["feeds"]:
        try:
            items = fetch_feed(feed)
        except Exception as e:
            errors.append(f"{feed['name']}: {e}")
            continue
        for it in items:
            pub = it["published"] or now
            if now - pub > MAX_AGE or it["link"] in seen_links or _norm(it["title"]) in seen_titles:
                continue
            assets, stimmung, score, kategorien, personen = classify(it["title"], config)
            if not assets:
                continue  # betrifft keins unserer Themen
            seen_links.add(it["link"])
            seen_titles.add(_norm(it["title"]))
            new_rows.append({"first_seen": now.isoformat(timespec="seconds"),
                             "published": pub.astimezone(timezone.utc).isoformat(timespec="seconds"),
                             "source": it["source"], "title": it["title"], "link": it["link"],
                             "assets": "|".join(assets), "stimmung": stimmung, "score": score,
                             "kategorien": "|".join(kategorien), "personen": "|".join(personen)})
    append_news(new_rows)

    fng = None
    try:
        fng = fetch_fear_greed()
    except Exception as e:
        errors.append(f"Fear & Greed: {e}")

    snapshot = {"timestamp": now.isoformat(), "neue_meldungen": len(new_rows), "fear_greed": fng,
                "assets": {}, "fehler": errors}
    for sym in config["assets"]:
        rows = recent_news(24, sym, now)
        snapshot["assets"][sym] = {**mood_of(rows),
                                   "kategorien": dict(Counter(k for r in rows for k in r["kategorien"].split("|") if k)),
                                   "personen": dict(Counter(k for r in rows for k in r["personen"].split("|") if k).most_common()),
                                   "schlagzeilen": [{"titel": r["title"], "quelle": r["source"], "stimmung": r["stimmung"],
                                                     "link": r["link"]} for r in rows[:5]]}
    people_rows = [r for r in recent_news(24, None, now) if r["personen"]]
    snapshot["personen"] = {}
    for r in people_rows:
        for name in r["personen"].split("|"):
            entry = snapshot["personen"].setdefault(name, {"anzahl": 0, "schlagzeilen": []})
            entry["anzahl"] += 1
            if len(entry["schlagzeilen"]) < 3:
                entry["schlagzeilen"].append({"titel": r["title"], "quelle": r["source"], "stimmung": r["stimmung"],
                                              "link": r["link"], "assets": r["assets"].split("|")})
    snapshot["personen"] = dict(sorted(snapshot["personen"].items(), key=lambda kv: -kv[1]["anzahl"]))
    (MEDIA / "snapshot.json").write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report = build_report(snapshot, now)
    (MEDIA / "REPORT.md").write_text(report, encoding="utf-8")
    print(report)
    for e in errors:
        print("WARNUNG:", e, file=sys.stderr)
    return 0


NAMES = {"BTC": "Bitcoin", "SOL": "Solana", "SPX": "S&P 500", "MARKT": "Allgemeiner Markt"}
ICON = {"positiv": "🟢", "negativ": "🔴", "neutral": "⚪"}


def build_report(snap, now):
    lines = ["# 📰 Media Watcher", "", f"Stand: **{fmt_time(now)} Uhr** (deutsche Zeit) · "
             f"{snap['neue_meldungen']} neue Meldungen in diesem Lauf", ""]
    fng = snap.get("fear_greed")
    if fng:
        week = f" (vor einer Woche: {fng['vor_einer_woche']})" if fng.get("vor_einer_woche") is not None else ""
        lines += [f"**Krypto-Stimmung (Fear & Greed Index):** {fng['wert']} von 100 – {fng['stimmung']}{week}", ""]
    lines += ["## Letzte 24 Stunden", "", "| Thema | Meldungen | 🟢 | 🔴 | Tendenz |", "|---|---:|---:|---:|---|"]
    for sym, a in snap["assets"].items():
        lines.append(f"| {NAMES.get(sym, sym)} | {a['anzahl']} | {a['positiv']} | {a['negativ']} | {a['tendenz']} |")
    lines.append("")
    if snap.get("personen"):
        lines += ["## 🗣️ Wichtige Personen (24 Std)", ""]
        for name, p in snap["personen"].items():
            lines.append(f"**{name}** – {p['anzahl']} {'Meldung' if p['anzahl'] == 1 else 'Meldungen'}")
            lines += [f"- {ICON[s['stimmung']]} [{s['titel']}]({s['link']}) – _{s['quelle']}_ "
                      f"({', '.join(NAMES.get(a, a) for a in s['assets'])})" for s in p["schlagzeilen"]]
            lines.append("")
    for sym, a in snap["assets"].items():
        if not a["schlagzeilen"]:
            continue
        lines += [f"### {NAMES.get(sym, sym)}", ""]
        if a["kategorien"]:
            lines.append("Kategorien: " + ", ".join(f"{k} ({v})" for k, v in a["kategorien"].items()))
            lines.append("")
        lines += [f"- {ICON[s['stimmung']]} [{s['titel']}]({s['link']}) – _{s['quelle']}_" for s in a["schlagzeilen"]]
        lines.append("")
    lines.append("_Stimmung = einfache Stichwort-Suche in den Überschriften (Wörter in `media/config.json`)._")
    if snap.get("fehler"):
        lines += ["", "⚠️ Probleme:", *[f"- {e}" for e in snap["fehler"]]]
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
