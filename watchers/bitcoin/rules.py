"""Eigene Regeln für diesen Watcher (optional).

Hier kommen später zusätzliche Faktoren hin. Die Funktion bekommt alle
berechneten Werte (ctx) und gibt eine Liste von Hinweisen zurück, die im
Bericht unter "Eigene Regeln" erscheinen.

ctx enthält u.a.:
  ctx["price"]        aktueller Kurs
  ctx["changes"]      {"15 Min": +0.4, "1 Std": -1.2, ...} in Prozent (oder None)
  ctx["day_high"]     Tageshoch,  ctx["day_low"]  Tagestief
  ctx["history"]      Liste von (zeit, kurs), älteste zuerst
"""


def check(ctx):
    notes = []
    # Beispiel (zum Aktivieren die # entfernen):
    # if ctx["price"] > 100000:
    #     notes.append("Kurs über 100.000!")
    return notes
