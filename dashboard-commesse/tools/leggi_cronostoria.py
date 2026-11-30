"""Legge una Cronostoria Commessa (PDF di Mago) e ne ricava i costi per tipo di documento.
Opzionale: li confronta con quelli calcolati dal database (--confronta).

Uso:   python3 tools/leggi_cronostoria.py cronostoria.pdf
       python3 tools/leggi_cronostoria.py cronostoria.pdf --confronta        (legge Mago in sola lettura)
       python3 tools/leggi_cronostoria.py cronostoria.pdf --json
Richiede: pip install pdfplumber.  Per --confronta anche pyodbc e la configurazione SQL (config/sql.json + Portachiavi).
Importante: genera la Cronostoria con «dalla data» molto indietro (es. 01/01/2000): il report taglia i documenti fuori periodo."""
import json, re, sys
from collections import defaultdict
from pathlib import Path

AMT = re.compile(r"^-?\d{1,3}(\.\d{3})*,\d{2}$")
HDR = [("Rapportino per Dipendente", "rapportini"), ("Rapportino per Commessa", "rapportini"), ("Bolla di Carico", "bolle"),
       ("Fattura di Acquisto", "fatture_acquisto"), ("Fattura Acconto", "fatture_acconto"), ("Ordine Fornitore", "ordini_fornitore"),
       ("Ordine Cliente", "ordini_cliente"), ("Fattura Nr", "fatture_vendita"), ("Nota di Credito", "note_credito"),
       ("DDT", "ddt"), ("Reso a Fornitore", "resi_fornitore"), ("Reso da cliente", "resi_cliente")]
COSTI = ["rapportini", "bolle", "fatture_acquisto", "fatture_acconto", "ddt", "resi_fornitore", "resi_cliente"]
ORDINE_VIEW = {6684684: "bolle", 6684685: "fatture_acquisto", 6684707: "fatture_acconto", 6684681: "ddt",
               6684706: "resi_fornitore", 6684703: "resi_cliente"}


def _num(s):
    return float(s.replace(".", "").replace(",", "."))


def leggi(percorso):
    import pdfplumber
    righe, periodo, intestazione = [], None, None
    tipo = None
    totale_report = None
    with pdfplumber.open(percorso) as pdf:
        n = len(pdf.pages)
        for pi, p in enumerate(pdf.pages):
            parole = p.extract_words()
            if pi == 0:
                testo = " ".join(w["text"] for w in parole if w["top"] < 100)
                m = re.search(r"dalla Data (\d\d/\d\d/\d{4}) alla Data (\d\d/\d\d/\d{4})", testo)
                periodo = m.groups() if m else None
                m = re.search(r"\b(S[A-Z0-9]{4}\w*)\b", testo)
                intestazione = m.group(1) if m else None
            corpo = [w for w in parole if 100 < w["top"] < 540]
            linee = defaultdict(list)
            for w in corpo:
                linee[round(w["top"] / 3)].append(w)
            for k in sorted(linee):
                L = sorted(linee[k], key=lambda w: w["x0"])
                txt = " ".join(w["text"] for w in L)
                if 60 <= L[0]["x0"] < 120:
                    for h, t in HDR:
                        if txt.startswith(h) and " Nr " in txt + " ":
                            tipo = t
                            break
                col = {}
                for w in L:
                    if AMT.match(w["text"]):
                        x = w["x1"]
                        c = "unit" if x < 548 else "tot" if x < 622 else "ordf" if x < 676 else "ordc" if x < 762 else "fatt"
                        col.setdefault(c, _num(w["text"]))
                if col:
                    righe.append(dict(pag=pi + 1, tipo=tipo, **col))
            if pi == n - 1:
                piede = [w for w in parole if w["top"] >= 540 and AMT.match(w["text"]) and 548 <= w["x1"] < 622]
                totale_report = _num(piede[0]["text"]) if piede else None
    tot = defaultdict(float)
    cnt = defaultdict(int)
    for r in righe:
        if r["tipo"] in COSTI and "tot" in r:
            tot[r["tipo"]] += r["tot"]; cnt[r["tipo"]] += 1
    fatt = sum(r.get("fatt", 0) for r in righe if r["tipo"] == "fatture_vendita")
    ordc = sum(r.get("ordc", 0) for r in righe if r["tipo"] == "ordini_cliente")
    costi = round(sum(tot.values()), 2)
    return dict(commessa=intestazione, periodo=periodo, pagine=n, costi={k: round(tot.get(k, 0.0), 2) for k in COSTI},
                righe={k: cnt.get(k, 0) for k in COSTI}, costi_totale=costi, totale_report=totale_report,
                quadra=(totale_report is not None and abs(costi - totale_report) < 0.05),
                fatturato=round(fatt, 2), ordine_cliente=round(ordc, 2))


def da_database(codice):
    """Costi per tipo di documento calcolati dal DB con le stesse regole della dashboard (sola lettura)."""
    R = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(R))
    from pipeline import sorgente_sql as S
    cfg = json.load(open(R / "config/soglie.json", encoding="utf-8"))
    f = R / "config/sql.json"
    if f.exists():
        cfg["sql"].update(json.load(open(f, encoding="utf-8")))
    conn = S.connetti(cfg["sql"])
    try:
        out = {k: 0.0 for k in COSTI}
        az = {cfg["sql"].get("azione_somma", 6291457): 1.0, cfg["sql"].get("azione_sottrae", 6291458): -1.0}
        for tipo, azione, imp in S.costi_commessa_documenti(conn, codice):
            k = ORDINE_VIEW.get(tipo)
            if k:
                out[k] += az.get(azione, 1.0) * float(imp or 0)
        out["rapportini"] = sum(float(v or 0) for (v,) in S.costi_commessa_rapportini(conn, codice))
    finally:
        conn.close()
    return {k: round(v, 2) for k, v in out.items()}


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__); return 1
    d = leggi(argv[0])
    if "--json" in argv:
        print(json.dumps(d, ensure_ascii=False, indent=1)); return 0
    print(f"Cronostoria {d['commessa']}: {d['pagine']} pagine, periodo {d['periodo'] and ' - '.join(d['periodo'])}")
    db = da_database(d["commessa"]) if "--confronta" in argv else None
    print(f"  {'tipo':18s}{'righe':>7s}{'Cronostoria':>16s}" + (f"{'Database':>16s}{'differenza':>14s}" if db else ""))
    for k in COSTI:
        if d["righe"][k] or (db and db[k]):
            riga = f"  {k:18s}{d['righe'][k]:7d}{d['costi'][k]:16,.2f}"
            if db:
                riga += f"{db[k]:16,.2f}{db[k] - d['costi'][k]:14,.2f}" + ("" if abs(db[k] - d["costi"][k]) < 0.05 else "   <-- DIFF")
            print(riga)
    print(f"  {'TOTALE COSTI':18s}{'':7s}{d['costi_totale']:16,.2f}" + (f"{sum(db.values()):16,.2f}{sum(db.values()) - d['costi_totale']:14,.2f}" if db else ""))
    print(f"  Totale stampato nel report: {d['totale_report']:,.2f}  ->  la lettura {'QUADRA' if d['quadra'] else 'NON QUADRA (controlla il PDF)'}"
          if d["totale_report"] is not None else "  Totale del report non trovato")
    print(f"  Fatturato {d['fatturato']:,.2f} · ordine cliente {d['ordine_cliente']:,.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
