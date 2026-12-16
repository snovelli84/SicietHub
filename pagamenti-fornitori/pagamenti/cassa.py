"""Cassa della commessa al momento dell'autorizzazione: la commessa ha i soldi per pagare questa fattura?

Dati dal cash flow di commessa di SICIET Commesse (dist/ia/commesse.json, già IVA compresa e con le ore dei
rapportini come uscite). Solo lettura, nessuna decisione automatica: è un'indicazione per il capo commessa.

  ok     cassa realizzata (incassato - pagato - personale) >= importo della fattura (quota della commessa)
  attesa la cassa di oggi non basta, ma i pagamenti in arrivo (fattura compresa) sono coperti dagli incassi in arrivo
  no     nemmeno con gli incassi in arrivo la commessa copre i pagamenti
  nd     nessun dato di cash flow (commessa interna, fuori perimetro, senza commessa)"""
import json
from pathlib import Path

from pagamenti import aziende

COMMESSE = Path(__file__).resolve().parent.parent.parent / "dashboard-commesse"
TOLLERANZA = 0.5          # euro: sotto questa differenza si considera pareggio


def carica():
    """codice commessa -> cash_flow, dal perimetro di SICIET Commesse."""
    f = COMMESSE / ("dist/ia/commesse.json" if aziende.corrente() == "siciet" else "dist/icem/ia/commesse.json")
    try:
        return {c["codice"]: c["cash_flow"] for c in json.loads(f.read_text(encoding="utf-8"))["commesse"] if c.get("cash_flow")}
    except (FileNotFoundError, KeyError, json.JSONDecodeError):
        return {}


def carica_clienti():
    """codice commessa -> dict(cliente, fatture=[fatture emesse al cliente con incassato/residuo]), dal perimetro di SICIET Commesse."""
    f = COMMESSE / ("dist/ia/commesse.json" if aziende.corrente() == "siciet" else "dist/icem/ia/commesse.json")
    try:
        return {c["codice"]: dict(cliente=c.get("cliente") or "", fatture=c.get("fatture_incassi") or [])
                for c in json.loads(f.read_text(encoding="utf-8"))["commesse"]}
    except (FileNotFoundError, KeyError, json.JSONDecodeError):
        return {}


def valuta(cf, importo):
    """cf = cash flow della commessa; importo = quota IVA compresa della fattura ancora da pagare."""
    if not cf or importo is None:
        return dict(esito="nd")
    importo = round(abs(importo), 2)
    cassa = round(cf.get("saldo", 0.0), 2)
    previsto = round(cf.get("saldo_previsto", 0.0), 2)
    altri = round(max(0.0, cf.get("pagamenti_previsti", 0.0) - importo), 2)
    if cassa - importo >= -TOLLERANZA:
        esito = "ok"
    elif previsto >= -TOLLERANZA:
        esito = "attesa"
    else:
        esito = "no"
    return dict(esito=esito, importo=importo, cassa=cassa, dopo=round(cassa - importo, 2),
                incassato=round(cf.get("incassi", 0.0), 2),
                uscite=round(cf.get("pagamenti_fornitori", 0.0) + cf.get("personale", 0.0), 2),
                da_incassare=round(cf.get("incassi_previsti", 0.0), 2), scaduto_clienti=round(cf.get("scaduto_clienti", 0.0), 2),
                altri_pagamenti=altri, saldo_previsto=previsto)


def applica(fatture):
    """Aggiunge a ogni quota di commessa di ogni fattura la chiave «cassa»."""
    cf = carica()
    for f in fatture:
        for q in f["commesse"]:
            imp = f["da_pagare"] * q.get("quota", 1.0) if f.get("da_pagare") is not None else None
            if f.get("tipo") == "Nota di credito" or (imp is not None and imp <= 0) or not q.get("commessa"):
                q["cassa"] = dict(esito="nd")
            else:
                q["cassa"] = valuta(cf.get(q["commessa"]), imp)
