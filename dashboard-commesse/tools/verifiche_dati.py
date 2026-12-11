"""Elenchi di controllo sui dati della dashboard (sola lettura: legge data/commesse.json, non tocca Mago).
Produce data/verifiche/verifiche_dati_<data>.xlsx con: date di chiusura, commesse chiuse senza data, margini estremi e costi a zero."""
import json
from datetime import date
from pathlib import Path

import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

QUI = Path(__file__).resolve().parent.parent
d = json.loads((QUI / "data" / "commesse.json").read_text())
L = d["commesse"]


def ultima_fattura(c):
    return max((f[0] for f in c.get("fatture_emesse") or [] if f and f[0]), default=None)


def base(c):
    return [c["codice"], c["descrizione"], c.get("capo") or "", c["cliente"], c["stato"], c["apertura"], c["chiusura"], c["ultima_attivita"], ultima_fattura(c)]


INTEST = ["Commessa", "Descrizione", "Capo commessa", "Cliente", "Stato", "Apertura", "Chiusura in Mago", "Ultima attività", "Ultima fattura"]


def proposta(c):
    return ultima_fattura(c) or c["ultima_attivita"]


fogli = []
imp = sorted((c for c in L if c["chiusura"] and c["apertura"] and c["chiusura"] < c["apertura"]), key=lambda c: c["codice"])
fogli.append(("Chiusura prima dell'apertura", INTEST + ["Data proposta", "Motivo"],
              [base(c) + [proposta(c), "chiusa il 31/12/2020, prima dell'apertura (probabile chiusura massiva di fine anno)" if c["chiusura"] == "2020-12-31" else "chiusura precedente all'apertura"] for c in imp]))
sd = sorted((c for c in L if "chiusa_senza_data" in c["anomalie"]), key=lambda c: c["codice"])
fogli.append(("Chiuse senza data", INTEST + ["Data proposta", "Motivo"], [base(c) + [proposta(c), "stato Chiusa ma nessuna data di chiusura nello storico stati"] for c in sd]))
estr = sorted((c for c in L if c["ricavi"] and c["ricavi"] > 5000 and c["mlc_pct"] is not None and c["mlc_pct"] < -30), key=lambda c: c["mlc_pct"])
fogli.append(("Margini molto negativi", INTEST + ["Ricavi", "Costi", "Margine %", "Ore lavorate", "Costi da prospetto"],
              [base(c) + [c["ricavi"], c["costi"], c["mlc_pct"], c["ore_lavorate"], c["costi_riepilogo"]] for c in estr]))
zero = sorted((c for c in L if c["ricavi"] and c["ricavi"] > 5000 and (not c["costi"] or c["costi"] < 0.02 * c["ricavi"])), key=lambda c: -c["ricavi"])
fogli.append(("Costi mancanti o irrisori", INTEST + ["Ricavi", "Costi", "Costi %", "Ore lavorate", "Ordine"],
              [base(c) + [c["ricavi"], c["costi"], round(100 * (c["costi"] or 0) / c["ricavi"], 1), c["ore_lavorate"], c["ordine_totale_sql"]] for c in zero]))

wb = openpyxl.Workbook()
wb.remove(wb.active)
for nome, intest, righe in fogli:
    ws = wb.create_sheet(nome[:31])
    ws.append(intest)
    for r in righe:
        ws.append(r)
    for i, h in enumerate(intest, 1):
        ws.cell(1, i).font = Font(bold=True, color="FFFFFF")
        ws.cell(1, i).fill = PatternFill("solid", fgColor="1B5FA8")
        ws.column_dimensions[get_column_letter(i)].width = 44 if h in ("Descrizione", "Cliente", "Motivo") else 16
    ws.freeze_panes = "B2"
out = QUI / "data" / "verifiche" / f"verifiche_dati_{date.today().isoformat()}.xlsx"
wb.save(out)
print(out)
for nome, _, righe in fogli:
    print(f"{nome}: {len(righe)}")
