# Krypto & Aktien Tracker

Ein kleines Skript, das **alle 15 Minuten automatisch** die Kurse von
Bitcoin, Ethereum, Solana und Apple abruft, sie speichert und zusammenfasst,
ob sie gestiegen oder gefallen sind.

👉 **Die aktuelle Zusammenfassung steht in [SUMMARY.md](SUMMARY.md).**

## Wie funktioniert das?

- **GitHub Action** (`.github/workflows/track.yml`): GitHub startet alle 15 Minuten
  kostenlos einen kleinen Computer, der das Skript ausführt. Hinweis: GitHub
  garantiert die Uhrzeit nicht genau, oft startet es ein paar Minuten später.
- **Skript** (`tracker/`): holt die Kurse von kostenlosen Quellen
  (CoinGecko für Krypto, Yahoo Finance für Aktien, kein API-Schlüssel nötig).
- **Verlauf** (`data/prices.csv`): jede Zeile ist ein Kurs zu einem Zeitpunkt.
  Diese Datei kann man auch in Excel öffnen.
- **Zusammenfassung** (`SUMMARY.md`): Veränderung über 15 Min, 1 Std, 24 Std und 7 Tage.

## Coins oder Aktien ändern

Alles steht in **`config.json`**. Beispiel für eine weitere Aktie:

```json
{ "symbol": "SAP", "name": "SAP", "source": "yahoo", "id": "SAP.DE" }
```

- Krypto: `"source": "coingecko"`, die `id` findet man in der Adresse auf
  coingecko.com (z.B. `coingecko.com/de/munze/`**`cardano`**).
- Aktien: `"source": "yahoo"`, die `id` ist das Kürzel von finance.yahoo.com
  (z.B. `AAPL`, `TSLA`, `SAP.DE` für die deutsche Börse in Euro).

## Später erweitern

Neue Datenquellen (z.B. weitere Faktoren) kommen als neue Datei in
`tracker/sources/` und werden in `tracker/sources/__init__.py` eingetragen.

## Selbst ausführen (optional)

```bash
python -m tracker.main
```
Braucht nur Python 3.9+, keine Zusatzpakete.
