"""Aktienkurse von Yahoo Finance (kostenlos, kein API-Schlüssel nötig).

Der Kurs kommt in der Währung der Börse (z.B. USD für Apple an der NASDAQ).
Für deutsche Börsen z.B. "SAP.DE" als id verwenden, dann ist es EUR.
"""
from urllib.parse import quote

from ..http import get_json

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range=1d"


def fetch(assets, currency):
    result = {}
    for a in assets:
        data = get_json(URL.format(ticker=quote(a["id"])))
        meta = data["chart"]["result"][0]["meta"]
        result[a["symbol"]] = {
            "price": float(meta["regularMarketPrice"]),
            "currency": meta.get("currency", "USD"),
        }
    return result
