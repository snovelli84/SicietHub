"""Confronto ricavi dashboard e riepilogo di Mago (IM_JobsCostsRevenuesSummary). SOLA LETTURA su Mago.
Spiega perché 61 commesse hanno ricavi diversi: il riepilogo SOMMA le note di credito (tipo 27066389), la dashboard le sottrae;
altri tipi documento del riepilogo (27066681, 27066677, 27066396) non sono fatture e la dashboard non li conta.
Produce data/verifiche/confronto_ricavi_<data>.xlsx"""
import json
import sys
from datetime import date
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R))
import openpyxl  # noqa: E402
from openpyxl.styles import Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

from pipeline import sorgente_sql as S  # noqa: E402

NOMI = {27066387: "fatture", 27066389: "note di credito", 27066681: "altro tipo 27066681", 27066677: "altro tipo 27066677", 27066396: "altro tipo 27066396"}
cfg = json.load(open(R / "config/soglie.json"))
cfg["sql"].update(json.load(open(R / "config/sql.json")))
cur = S.connetti(cfg["sql"]).cursor()
cur.execute("select left(Job,5), DocumentType, sum(TotalRevenues) from IM_JobsCostsRevenuesSummary where TotalRevenues<>0 group by left(Job,5), DocumentType")
per = {}
for g, t, v in cur.fetchall():
    per.setdefault(g, {})[t] = float(v or 0)
L = json.load(open(R / "data/commesse.json"))["commesse"]
righe = []
for c in L:
    p = per.get(c["codice"], {})
    riep = sum(p.values())
    diff = round(riep - (c["ricavi"] or 0), 2)
    if abs(diff) <= 1:
        continue
    nc, altri = p.get(27066389, 0.0), sum(v for t, v in p.items() if t not in (27066387, 27066389))
    cause = "Note di credito sommate da Mago" if abs(diff - 2 * nc) <= 1 else ("Ricavi di altro tipo documento nel riepilogo" if abs(diff - altri) <= 1 else "Da guardare (mix)")
    righe.append([c["codice"], c["descrizione"], c.get("capo") or "", c["stato"], round(riep, 2), c["ricavi"], diff, round(p.get(27066387, 0), 2), round(nc, 2), round(altri, 2), cause])
righe.sort(key=lambda r: -abs(r[6]))
H = ["Commessa", "Descrizione", "Capo", "Stato", "Ricavi riepilogo Mago", "Ricavi dashboard", "Differenza", "Fatture", "Note di credito (valore nel riepilogo)", "Altri tipi documento", "Causa"]
wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Differenze ricavi"
ws.append(H)
for r in righe:
    ws.append(r)
for i, h in enumerate(H, 1):
    ws.cell(1, i).font = Font(bold=True, color="FFFFFF")
    ws.cell(1, i).fill = PatternFill("solid", fgColor="1B5FA8")
    ws.column_dimensions[get_column_letter(i)].width = 46 if h in ("Descrizione", "Causa") else 18
ws.freeze_panes = "B2"
out = R / "data/verifiche" / f"confronto_ricavi_{date.today().isoformat()}.xlsx"
wb.save(out)
print(out)
from collections import Counter  # noqa: E402
print(len(righe), Counter(r[10] for r in righe))
