"""Scadenze degli interventi Acquedotto del Fiora (capitolato): dal momento in cui arriva la richiesta parte il conto alla rovescia,
se si supera l'ora di fine intervento si applicano penali. Ore solari (24 su 24).
FEM1 entro 3 h (obiettivo di risoluzione 12 h), FEM2 36 h, FEM3 5 giorni, FEM4 10 giorni; NSLA: data fine scritta a mano (quella che si vede su SAP).
Livelli: in_regola, in_scadenza (trascorsa metà del tempo), urgente (resta il 20% o meno), scaduto, chiuso (intervento completato)."""
from datetime import datetime, timedelta

PRIORITA = ("FEM1", "FEM2", "FEM3", "FEM4", "NSLA")
ORE = {"FEM1": 3, "FEM2": 36, "FEM3": 120, "FEM4": 240}
OBIETTIVO = {"FEM1": 12}
FORMATO = "%Y-%m-%d %H:%M"
SOGLIA_NSLA = {"in_scadenza": 48, "urgente": 12}      # ore che mancano, per NSLA (non si sa da quando conta)


def _dt(s):
    for f in (FORMATO, "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, f)
        except (TypeError, ValueError):
            pass
    return None


def normalizza(s):
    """«2026-12-10T12:10» o «2026-12-10 12:10» -> «2026-12-10 12:10»; vuoto resta vuoto; altro -> ValueError."""
    s = " ".join(str(s or "").replace("T", " ").split())
    if not s:
        return ""
    d = _dt(s)
    if not d:
        raise ValueError("data e ora non valide (usa AAAA-MM-GG HH:MM)")
    return d.strftime(FORMATO)


def _testo(ore):
    ore = abs(ore)
    if ore < 1:
        return f"{int(ore * 60)} min"
    if ore < 48:
        return f"{int(ore)} h {int(round((ore - int(ore)) * 60)):02d} min" if ore < 10 else f"{int(round(ore))} h"
    return f"{int(ore // 24)} g {int(round(ore % 24))} h"


def calcola(o, adesso=None):
    """o: dict dell'ODL (priorita, ricevuto_il, data_fine_esecuzione, stato). -> None se non ha scadenza, altrimenti dict."""
    adesso = adesso or datetime.now()
    p = (o.get("priorita") or "").upper()
    ric = _dt(o.get("ricevuto_il"))
    if p in ORE and ric:
        fine = ric + timedelta(hours=ORE[p])
        totale = ORE[p]
    elif p == "NSLA" and o.get("data_fine_esecuzione"):
        fine = datetime.strptime(o["data_fine_esecuzione"] + " 23:59", FORMATO)
        totale = None
    else:
        return None
    residuo = (fine - adesso).total_seconds() / 3600
    if o.get("stato") == "Completato":
        livello = "chiuso"
    elif residuo <= 0:
        livello = "scaduto"
    elif totale:
        livello = "urgente" if residuo <= totale * 0.2 else "in_scadenza" if residuo <= totale * 0.5 else "in_regola"
    else:
        livello = "urgente" if residuo <= SOGLIA_NSLA["urgente"] else "in_scadenza" if residuo <= SOGLIA_NSLA["in_scadenza"] else "in_regola"
    r = dict(scadenza=fine.strftime(FORMATO), livello=livello, residuo_ore=round(residuo, 2),
             testo=("scaduto da " if residuo <= 0 else "mancano ") + _testo(residuo) if livello != "chiuso" else "")
    if p in OBIETTIVO and ric:
        r["obiettivo"] = (ric + timedelta(hours=OBIETTIVO[p])).strftime(FORMATO)
    return r
