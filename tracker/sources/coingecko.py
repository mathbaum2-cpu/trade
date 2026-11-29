"""Kryptokurse von CoinGecko (kostenlos, kein API-Schlüssel nötig)."""
from urllib.parse import urlencode

from ..http import get_json

URL = "https://api.coingecko.com/api/v3/simple/price"


def fetch(assets, currency):
    ids = ",".join(a["id"] for a in assets)
    data = get_json(f"{URL}?{urlencode({'ids': ids, 'vs_currencies': currency})}")
    result = {}
    for a in assets:
        price = data.get(a["id"], {}).get(currency)
        if price is not None:
            result[a["symbol"]] = {"price": float(price), "currency": currency.upper()}
    return result
