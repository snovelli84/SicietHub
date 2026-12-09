"""Importa in SICIET Interventi Fiora il prezzario e l'elenco interventi dei file Excel di oggi.
  python tools/importa.py --prezzario 0_Interventi1941.xlsx --versione "Fiora 2025" [--elenco S1941_elenco_interventi.xlsx] [--dati cartella]
Il prezzario sostituisce quello presente (i preferiti già scelti restano); l'elenco aggiunge solo gli ODL che mancano."""
import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from importazione import consuntivo, elenco, importa_elenco, prezzario  # noqa: E402


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prezzario")
    ap.add_argument("--versione", default="")
    ap.add_argument("--elenco")
    ap.add_argument("--consuntivi", nargs="+", help="file «resoconto intervento» xlsx, uno per ODL")
    ap.add_argument("--commessa", default="S1941", help="a quale commessa appartengono prezzario ed elenco (default S1941)")
    ap.add_argument("--dati")
    a = ap.parse_args()
    if a.dati:
        os.environ["SICIET_INTERVENTI_DATI"] = a.dati
    import archivio
    if a.prezzario:
        voci, pref = prezzario(a.prezzario)
        n = archivio.carica_prezzario(voci, a.versione or Path(a.prezzario).stem, commessa=a.commessa)
        for cod, nota in pref:
            archivio.preferito(cod, True, "importazione", commessa=a.commessa)
        print(f"Prezzario: {n} voci, {len(pref)} preferiti")
    if a.elenco:
        nuovi, esistenti = importa_elenco(archivio, elenco(a.elenco), a.commessa)
        print(f"Elenco: {nuovi} interventi importati, {esistenti} già presenti")

    for f in a.consuntivi or []:
        t, righe, tot = consuntivo(f)
        with archivio._db() as c:
            o = c.execute("SELECT id, caposquadra FROM odl WHERE odl=? AND commessa=? ORDER BY (oda=?) DESC", (t["odl"], a.commessa, t.get("oda", ""))).fetchone()
        if not o:
            print(f"{Path(f).name}: ODL {t['odl']} non è nell'elenco, saltato")
            continue
        with archivio._db() as c:                  # il file può avere il codice con maiuscole diverse dal prezzario
            for r in righe:
                if r["codice"] and not r.get("materiale"):
                    m = c.execute("SELECT codice FROM prezzario WHERE codice=? COLLATE NOCASE", (r["codice"],)).fetchall()
                    if len(m) == 1:
                        r["codice"] = m[0][0]
        try:
            d = archivio.salva_righe(o["id"], righe, "importazione")
        except ValueError as e:
            print(f"ODL {t['odl']}: NON importato ({e}) - {Path(f).name}")
            continue
        diff = d["totale_netto"] - (tot or 0)
        with archivio._db() as c:
            c.execute("UPDATE odl SET n_consuntivo=COALESCE(?, n_consuntivo), data_consuntivo=? WHERE id=?", (t.get("n") or None, t.get("data", ""), o["id"]))
            sq = [x.strip() for x in t.get("squadra", "").split("-") if x.strip()]
            if sq and not o["caposquadra"]:
                c.execute("UPDATE odl SET caposquadra=?, secondo_tecnico=? WHERE id=?", (sq[0], sq[1] if len(sq) > 1 else "", o["id"]))
        print(f"ODL {t['odl']}: {len(righe)} righe, netto {d['totale_netto']:.4f} (file {tot:.4f}) {'OK' if abs(diff) < 0.005 else 'DIFFERENZA ' + format(diff, '.2f')}")
