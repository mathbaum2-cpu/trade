"""Kleiner Helfer zum Abrufen von JSON aus dem Internet (ohne Zusatzpakete)."""
import json
import time
import urllib.request

USER_AGENT = "Mozilla/5.0 (price-tracker; +https://github.com)"


def get_json(url, retries=3, timeout=20):
    last_error = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:  # Netzwerkfehler, Rate-Limit, ...
            last_error = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Abruf fehlgeschlagen: {url} ({last_error})")
