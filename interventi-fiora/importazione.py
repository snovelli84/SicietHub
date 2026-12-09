"""Lettura dei file Excel: prezzario, elenco interventi, resoconto intervento (consuntivo)."""
import datetime
import re
from pathlib import Path

import openpyxl


def iso(v):
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime("%Y-%m-%d")
    return ""


def testo(v):
    return " ".join(str(v).split()) if v not in (None, "-") else ""


def num(v):
    return float(v) if isinstance(v, (int, float)) else None


def prezzario(percorso):
    wb = openpyxl.load_workbook(percorso, data_only=True, read_only=True)
    voci, visti = [], set()
    for r in wb["TlcOC"].iter_rows(min_row=2, max_col=6, values_only=True):
        cod = testo(r[0])
        if not cod or cod in visti:
            continue
        visti.add(cod)
        voci.append(dict(codice=cod, descrizione=testo(r[1]), um=testo(r[2]), prezzo=num(r[3]) or 0, sconto1=num(r[4]) or 0, sconto2=num(r[5]) or 0))
    pref = []
    if "Preferiti" in wb.sheetnames:
        for r in wb["Preferiti"].iter_rows(min_row=2, max_col=7, values_only=True):
            if testo(r[0]) in visti:
                pref.append((testo(r[0]), testo(r[6])))
    return voci, pref


ALIAS = [("pos", "pos"), ("odl", "odl"), ("oda", "oda"), ("data ricevimento", "data_richiesta"), ("data richiesta", "data_richiesta"),
         ("data fine esecuzione", "data_fine_esecuzione"), ("comune", "comune"), ("descrizione impianto", "impianto"), ("descrizione intervento", "intervento"),
         ("priorit", "priorita"), ("commessa", "commessa"), ("tecnico siciet caposquadra", "caposquadra"), ("tecnico caposquadra", "caposquadra"),
         ("secondo tecnico", "secondo_tecnico"), ("stato", "stato"), ("data prevista", "data_prevista"), ("data inizio", "data_inizio"),
         ("data termine", "data_termine"), ("note tecniche", "note_tecniche"), ("data invio contabilit", "data_invio_contabilita"),
         ("importo richiesto", "importo_precedente"), ("numero", "n_consuntivo"), ("intervento misto", "tipo_intervento"), ("misto", "tipo_intervento"),
         ("ultimo aggiornamento sap", "ultimo_sap"), ("contabilizzato su sal", "sal_n"), ("importo contabilizzato netto", "importo_sal"), ("importo passato in sal", "importo_sal")]
DATE_C = {"data_richiesta", "data_fine_esecuzione", "data_prevista", "data_inizio", "data_termine", "data_invio_contabilita", "ultimo_sap"}


def elenco(percorso):
    """Elenco interventi (Excel di Pennisi). Le colonne si riconoscono dalle intestazioni, quindi vanno bene i vari formati (S1941, S1856…)."""
    ws = openpyxl.load_workbook(percorso, data_only=True).worksheets[0]
    righe = list(ws.iter_rows(values_only=True))
    h = next((i for i, r in enumerate(righe[:30]) if len(r) > 1 and testo(r[0]).lower().startswith("pos") and testo(r[1]).upper() == "ODL"), None)
    if h is None:
        raise ValueError("non trovo la riga delle intestazioni (Pos. | ODL | …)")
    col = {}
    for i, v in enumerate(righe[h]):
        t = " ".join(str(v or "").lower().split())
        for pref, campo in ALIAS:
            if t.startswith(pref) and campo not in col:
                col[campo] = i
                break
    out = []
    for r in righe[h + 1:]:
        odl = testo(r[col["odl"]])
        if not odl.isdigit():
            continue
        o = {}
        for campo, i in col.items():
            v = r[i] if i < len(r) else None
            if campo in DATE_C:
                o[campo] = iso(v)
            elif campo in ("importo_precedente", "importo_sal"):
                o[campo] = num(v)
            elif campo == "n_consuntivo":
                o[campo] = int(v) if isinstance(v, (int, float)) and v else None
            else:
                o[campo] = testo(v)
        o["odl"] = odl
        o["stato"] = o.get("stato") if o.get("stato") in ("Da eseguire", "In corso", "Sospeso", "Completato") else "Da eseguire"
        o["priorita"] = o.get("priorita") or "Standard"
        o.setdefault("pos", "")
        out.append(o)
    return out


def importa_elenco(archivio, voci, commessa):
    """Aggiunge gli ODL che mancano (quelli già presenti non si toccano). -> (nuovi, già presenti)"""
    nuovi = esistenti = 0
    with archivio._db() as c:
        for o in voci:
            if c.execute("SELECT 1 FROM odl WHERE commessa=? AND odl=? AND oda=?", (commessa, o["odl"], o.get("oda", ""))).fetchone():
                esistenti += 1
                continue
            campi = {k: v for k, v in o.items() if v is not None and k not in ("commessa", "pos")}
            if o.get("pos"):
                campi["pos"] = o["pos"]
            else:
                campi["pos"] = "%04d" % (1 + max([int(p[0]) for p in c.execute("SELECT pos FROM odl WHERE commessa=?", (commessa,)) if str(p[0]).isdigit()] or [0]))
            campi.update(commessa=commessa, creato_il=archivio._ora(), aggiornato_il=archivio._ora(), aggiornato_da="importazione")
            cur = c.execute(f"INSERT INTO odl({','.join(campi)}) VALUES ({','.join('?' * len(campi))})", list(campi.values()))
            archivio._evento(c, "importazione", cur.lastrowid, "importato dall'elenco Excel", f"ODL {o['odl']}")
            nuovi += 1
    return nuovi, esistenti


def consuntivo(percorso):
    """Legge un file «resoconto intervento» (come 0007_ODL…xlsx) -> (dati intestazione, righe, totale netto del file)."""
    ws = openpyxl.load_workbook(percorso, data_only=True).worksheets[0]
    righe_f = list(ws.iter_rows(values_only=True))
    t = {}
    inizio = None
    for i, r in enumerate(righe_f):
        et = testo(r[0]) if r[0] is not None else ""
        if any(isinstance(x, str) and x.upper().startswith("CONSUNTIVO") for x in r):
            t["n"] = next((int(x) for x in r[1:] if isinstance(x, (int, float))), None)
            t["data"] = next((iso(x) for x in r[1:] if isinstance(x, datetime.datetime)), "")
        for chiave, nome in (("Numero O.D.L.", "odl"), ("Numero O.D.A.", "oda"), ("Componenti squadra", "squadra")):
            if et.startswith(chiave):
                t[nome] = testo(next((x for x in r[1:] if x is not None), ""))
        if et == "DATA":
            inizio = i + 1
    righe, data, tot = [], "", None
    for r in righe_f[inizio:]:
        if testo(r[0]).upper().startswith("TOTALE"):
            tot = [x for x in r if isinstance(x, (int, float))][-1]
            break
        if not r[1]:
            continue
        data = iso(r[0]) or data
        cod = testo(r[2])
        d = dict(data=data, codice=cod, quantita=num(r[4]) or 0, nota=testo(r[11]))
        if not cod:                              # materiale fuori prezzario: nel file c'è già il costo ricaricato
            d.update(materiale=True, descrizione=testo(r[1]), um=testo(r[3]) or "cad.", prezzo=num(r[5]) or 0)
        righe.append(d)
    try:
        t["odl"] = str(int(float(t["odl"])))
    except (ValueError, KeyError):                # cella con formula rotta (#N/A): il numero è nel nome del file
        m = re.search(r"ODL(\d{6,12})", Path(percorso).name)
        t["odl"] = m[1] if m else ""
    return t, righe, tot
