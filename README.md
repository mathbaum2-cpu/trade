# Krypto & Aktien Tracker

Alle **15 Minuten** holt GitHub automatisch die Kurse, speichert sie und
jeder **Watcher** schreibt seinen eigenen Bericht.

👉 **Übersicht über alles: [SUMMARY.md](SUMMARY.md)**

| Watcher | Bericht |
|---|---|
| Bitcoin | [watchers/bitcoin/REPORT.md](watchers/bitcoin/REPORT.md) |
| Solana | [watchers/solana/REPORT.md](watchers/solana/REPORT.md) |
| S&P 500 | [watchers/sp500/REPORT.md](watchers/sp500/REPORT.md) |

## Wie funktioniert das?

- **GitHub Action** (`.github/workflows/track.yml`): GitHub startet alle 15 Minuten
  einen kleinen Computer, der das Skript ausführt. Oft ein paar Minuten später, das ist normal.
- **Watcher** (`watchers/<name>/`): ein Ordner pro Coin/Aktie/Index.
  - `watcher.json`: was beobachtet wird und ab wie viel Prozent Bewegung gewarnt wird
  - `rules.py`: Platz für eigene Regeln und weitere Faktoren
  - `REPORT.md`: der Bericht mit „Kurz gesagt“ zum Vorlesen, Kurs, Trend, Volumen, Marktwert, Hoch/Tief, Warnungen
  - `snapshot.json`: dieselben Infos maschinenlesbar (für Claude)
  - `alerts.csv`: alle bisherigen Warnungen
- **Verlauf** (`data/prices.csv`): alle Kurse mit Uhrzeit, lässt sich in Excel öffnen.
- **Faktoren** (`data/extras.csv`): Volumen, Marktwert usw. mit Uhrzeit.
- Kursquellen: CoinGecko (Krypto) und Yahoo Finance (Aktien/Indizes), ohne API-Schlüssel.

## Media Watcher

Ein Watcher für den ganzen Markt (`media/`). Er läuft im selben 15-Minuten-Takt **vor** den Kursen
(die Kurse kommen 2 Minuten später).

- Liest Nachrichten aus Google News, CoinDesk und Cointelegraph (`media/config.json` → `feeds`).
- Markiert jede Meldung: **für wen** (BTC, SOL, SPX oder MARKT), **Stimmung** (positiv/negativ/neutral)
  und **Kategorien** (z.B. „schwerer Schaden“, „Regulierung“). Alles über Stichwörter in `media/config.json`.
- Holt den **Fear & Greed Index** (Stimmung im Kryptomarkt, 0 = extreme Angst, 100 = extreme Gier).
- Ergebnis: [media/REPORT.md](media/REPORT.md), alle Meldungen in `data/news.csv`.
  Jeder Coin-Watcher übernimmt die Meldungen, die ihn betreffen.

**X / wichtige Personen:** Der Watcher sucht gezielt nach Meldungen über Posts und Aussagen von Personen wie
Elon Musk, Donald Trump, Jerome Powell oder CEOs (Liste unter `people` in `media/config.json`). Meldungen über
Posts auf X oder Truth Social bekommen die Kategorie „Social Media“. Direkt von X lesen geht nur über die
kostenpflichtige X-API; hier kommen die Posts über die Nachrichten, die darüber berichten.

Neue Kategorie anlegen: in `media/config.json` unter `categories` einen Namen mit Stichwörtern eintragen.

## Neuen Watcher hinzufügen

Einen Watcher-Ordner kopieren, umbenennen und `watcher.json` anpassen. Beispiel Nvidia:

```json
{
  "symbol": "NVDA",
  "name": "Nvidia",
  "type": "aktie",
  "source": "yahoo",
  "id": "NVDA",
  "alerts": { "move_15min_pct": 1.0, "move_1h_pct": 2.0, "move_24h_pct": 4.0 }
}
```

- Krypto: `"source": "coingecko"`, `"type": "krypto"`, die `id` steht in der Adresse auf coingecko.com.
- Aktien/Indizes: `"source": "yahoo"`, die `id` ist das Kürzel von finance.yahoo.com
  (z.B. `NVDA`, `SAP.DE`, `^GSPC` für den S&P 500).

## Selbst ausführen (optional)

```bash
python -m tracker.main
```
Braucht nur Python 3.9+, keine Zusatzpakete.
