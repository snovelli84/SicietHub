"""Dati per Energia presi da Mago, in SOLA LETTURA (connessione e utente di SICIET Pagamenti Fornitori).

1. Costi Enel di luce e gas della sede: proposte da confermare (mai sovrascritto un valore già presente).
2. Carte Q8 ed Enilive: gli allegati delle fatture, letti poi dal caricatore della pagina."""
import base64
import json
import re
import sys
from datetime import date
from pathlib import Path

import archivio as A

PAGAMENTI = Path(__file__).resolve().parent.parent / "pagamenti-fornitori"
SCARTATE = A.DB.parent / "mago_scartate.json"
ENEL, Q8, ENILIVE = "01556", "01667", "02867"
NOTA_CREDITO = 9830402
SOGLIA_SEDE_LUCE = 200.0          # sotto: è la piccola fornitura di un altro punto di prelievo, non la sede
SITO = "S1 Sede Orbetello (Via Puglia 6)"
UM = {"elettrico": "kWh", "gas": "Smc"}


def _righe(sql, *p):
    if not sql.lstrip().upper().startswith("SELECT"):
        raise ValueError("solo SELECT")
    if str(PAGAMENTI) not in sys.path:
        sys.path.append(str(PAGAMENTI))
    from pagamenti import mago
    conn = mago.connetti()
    try:
        return conn.cursor().execute(sql, p).fetchall()
    finally:
        conn.close()


def fatture_enel(dal):
    """Fatture Enel senza commessa (quelle su commessa riguardano lavori per clienti)."""
    r = _righe("SELECT h.SupplierDocNo, h.DocumentDate, h.DocumentType, s.TaxableAmount, s.TotalAmount, "
               "(SELECT TOP 1 d.Description FROM MA_PurchaseDocDetail d WHERE d.PurchaseDocId = h.PurchaseDocId ORDER BY d.Line) "
               "FROM MA_PurchaseDoc h LEFT JOIN MA_PurchaseDocSummary s ON s.PurchaseDocId = h.PurchaseDocId "
               "WHERE h.Supplier = ? AND h.DocumentDate >= ? AND (h.Job IS NULL OR h.Job = '') ORDER BY h.DocumentDate DESC", ENEL, dal)
    return [dict(numero=(n or "").strip().lstrip("0"), data=str(d)[:10], nota_credito=t == NOTA_CREDITO,
                 imponibile=round(float(i or 0), 2), totale=round(float(tot or 0), 2), descrizione=(x or "")) for n, d, t, i, tot, x in r]


def proposte(fatture, voci, scartate=()):
    """Che cosa si può proporre: solo le fatture il cui numero non compare già da nessuna parte nei dati di Energia."""
    testo = json.dumps([v["dati"] for v in voci], ensure_ascii=False)
    mensili = {v["chiave"]: v["dati"] for v in voci if v["tipo"] == "mensile"}
    out = []
    for f in fatture:
        if not f["numero"] or f["numero"] in testo or f["numero"] in scartate:
            continue
        vettore = "gas" if "GAS NATURALE" in f["descrizione"].upper() else "elettrico" if "ENERGIA ELETTRICA" in f["descrizione"].upper() else None
        anno, mese = int(f["data"][:4]), int(f["data"][5:7]) - 1          # le bollette arrivano il mese dopo il consumo
        if mese == 0:
            anno, mese = anno - 1, 12
        p = dict(f, vettore=vettore, anno=anno, mese=mese, problema=None)
        gia = mensili.get(f"{anno}|{mese}|{vettore}")
        if f["nota_credito"]:
            p["problema"] = "nota di credito: da registrare a mano"
        elif vettore is None:
            p["problema"] = "tipo di fornitura non riconosciuto"
        elif vettore == "elettrico" and abs(f["imponibile"]) < SOGLIA_SEDE_LUCE:
            p["problema"] = "importo piccolo: probabile altro punto di prelievo, non la sede"
        elif gia and gia.get("costo") is not None:
            p["problema"] = f"il mese ha già un costo ({gia['costo']:.2f} €): non lo sovrascrivo"
        out.append(p)
    return out


def _scartate():
    try:
        return set(json.loads(SCARTATE.read_text()))
    except (FileNotFoundError, ValueError):
        return set()


def elenco():
    return proposte(fatture_enel(f"{date.today().year}-01-01"), A.leggi(), _scartate())


def decidi(numero, azione, operatore, postazione=""):
    """Conferma (scrive il costo del mese) o scarta. Gli importi si rileggono da Mago, non arrivano dal browser."""
    p = next((x for x in elenco() if x["numero"] == str(numero)), None)
    if not p:
        raise ValueError("proposta non trovata (forse già registrata)")
    if azione == "scarta":
        SCARTATE.write_text(json.dumps(sorted(_scartate() | {p["numero"]})))
        return
    if azione != "conferma" or p["problema"]:
        raise ValueError(p["problema"] or "azione non valida")
    A.salva([voce_mensile(p, A.leggi())], operatore, postazione)


def voce_mensile(p, voci):
    chiave = f"{p['anno']}|{p['mese']}|{p['vettore']}"
    gia = next((v["dati"] for v in voci if v["tipo"] == "mensile" and v["chiave"] == chiave), None)
    d = dict(gia or dict(anno=p["anno"], mese=p["mese"], sito=SITO, vettore=p["vettore"], quantita=None, um=UM[p["vettore"]], note=""))
    nota = f"Costo da Mago, fattura Enel n. {p['numero']} del {p['data']}"
    d.update(costo=p["imponibile"], costo_iva=p["totale"], note=(f"{d.get('note')}; {nota}" if d.get("note") else nota)[:600])
    return dict(tipo="mensile", chiave=chiave, dati=d)


def _allegati(fornitore, estensione, dal):
    ids = [r[0] for r in _righe("SELECT PurchaseDocId FROM MA_PurchaseDoc WHERE Supplier = ? AND DocumentDate >= ?", fornitore, dal)]
    if not ids:
        return []
    segni = ",".join("?" * len(ids))
    return _righe(f"SELECT Name, ExtensionType, BinaryContent FROM SICIET_DMS_M4.dbo.vw_SICIET_AllegatiAcquisti "
                  f"WHERE PrimaryKeyValue IN ({segni}) AND LOWER(ExtensionType) = ?", *[f"PurchaseDocId:{int(i)};" for i in ids], estensione)


def file_carte(dal=None):
    """Allegati delle fatture delle carte carburante (Q8: zip con estensione .CSV; Enilive: PDF), in base64 per la pagina."""
    dal = dal or f"{date.today().year}-01-01"
    visti, out = set(), []
    for fornitore, est in ((Q8, ".csv"), (ENILIVE, ".pdf")):
        for nome, _, contenuto in _allegati(fornitore, est, dal):
            b = bytes(contenuto or b"")
            if b and b not in visti:
                visti.add(b)
                out.append(dict(nome=nome if nome.lower().endswith(est) else nome + est, b64=base64.b64encode(b).decode()))
    return out
