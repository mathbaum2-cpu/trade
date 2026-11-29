"""Datenquellen. Jede Quelle bekommt eine Liste von Assets und gibt
{symbol: {"price": float, "currency": str}} zurück.

Neue Quelle hinzufügen: Datei in diesem Ordner anlegen, eine Funktion
fetch(assets, currency) schreiben und hier in SOURCES eintragen.
"""
from . import coingecko, yahoo

SOURCES = {
    "coingecko": coingecko.fetch,
    "yahoo": yahoo.fetch,
}
