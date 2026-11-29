"""Aktien- und Indexkurse von Yahoo Finance (kostenlos, kein API-Schlüssel nötig).

Der Kurs kommt in der Währung der Börse (z.B. USD für den S&P 500).
Für deutsche Börsen z.B. "SAP.DE" als id verwenden, dann ist es EUR.
"""
import time
from urllib.parse import quote

from ..http import get_json

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range=1mo"


def _pct(new, old):
    return (new - old) / old * 100 if new is not None and old else None


def fetch(assets, currency):
    result = {}
    for a in assets:
        data = get_json(URL.format(ticker=quote(a["id"])))
        res = data["chart"]["result"][0]
        meta = res["meta"]
        price = float(meta["regularMarketPrice"])

        # Tagesschlusskurse des letzten Monats -> Veränderung über Tage
        closes = [c for c in (res.get("indicators", {}).get("quote", [{}])[0].get("close") or []) if c is not None]
        volumes = [v for v in (res.get("indicators", {}).get("quote", [{}])[0].get("volume") or []) if v]
        prev_close = meta.get("chartPreviousClose") if len(closes) < 2 else closes[-2]
        period = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
        now = time.time()
        market_open = bool(period) and period.get("start", 0) <= now <= period.get("end", 0)

        result[a["symbol"]] = {
            "price": price,
            "currency": meta.get("currency", "USD"),
            "extra": {
                "volume_day": meta.get("regularMarketVolume"),
                "volume_avg_1mo": sum(volumes[:-1]) / len(volumes[:-1]) if len(volumes) > 1 else None,
                "day_high": meta.get("regularMarketDayHigh"),
                "day_low": meta.get("regularMarketDayLow"),
                "high_52w": meta.get("fiftyTwoWeekHigh"),
                "low_52w": meta.get("fiftyTwoWeekLow"),
                "change_day_pct": _pct(price, prev_close),
                "change_5d_pct": _pct(price, closes[-6]) if len(closes) >= 6 else None,
                "change_1mo_pct": _pct(price, closes[0]) if closes else None,
                "market_open": market_open,
            },
        }
    return result
