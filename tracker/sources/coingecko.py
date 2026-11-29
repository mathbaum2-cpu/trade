"""Kryptokurse von CoinGecko (kostenlos, kein API-Schlüssel nötig).

Liefert neben dem Kurs auch Faktoren wie Volumen, Marktwert und Allzeithoch.
"""
from urllib.parse import urlencode

from ..http import get_json

URL = "https://api.coingecko.com/api/v3/coins/markets"


def fetch(assets, currency):
    params = {"vs_currency": currency, "ids": ",".join(a["id"] for a in assets),
              "price_change_percentage": "1h,24h,7d,30d"}
    rows = {r["id"]: r for r in get_json(f"{URL}?{urlencode(params)}")}
    result = {}
    for a in assets:
        r = rows.get(a["id"])
        if not r or r.get("current_price") is None:
            continue
        result[a["symbol"]] = {
            "price": float(r["current_price"]),
            "currency": currency.upper(),
            "extra": {
                "volume_24h": r.get("total_volume"),
                "market_cap": r.get("market_cap"),
                "market_cap_rank": r.get("market_cap_rank"),
                "high_24h": r.get("high_24h"),
                "low_24h": r.get("low_24h"),
                "change_1h_pct": r.get("price_change_percentage_1h_in_currency"),
                "change_24h_pct": r.get("price_change_percentage_24h_in_currency"),
                "change_7d_pct": r.get("price_change_percentage_7d_in_currency"),
                "change_30d_pct": r.get("price_change_percentage_30d_in_currency"),
                "ath": r.get("ath"),
                "ath_change_pct": r.get("ath_change_percentage"),
            },
        }
    return result
