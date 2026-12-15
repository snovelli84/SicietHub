"""Dati giornalieri dei contatori (sistema di telecontrollo «003-SICIET FV20»), dalla cartella condivisa «Diagnosi energetica».
Ogni notte alle 00:10 il sistema scrive SICIET_Energie_24hGG-MM-AA HHhMMm.xls con i valori del giorno prima (una riga, una colonna
per contatore); i CSV annuali «Energia <contatore> AAAA.csv» servono per lo storico. Si salva in una tabella a parte (giornalieri)
dello stesso database: non entra nelle «voci» che sincronizzano le pagine. Sola lettura sulla cartella condivisa."""
import csv
import json
import re
import subprocess
import sys
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import archivio as A

CARTELLA = Path("/Volumes/Diagnosi energetica")
URL_SMB = "smb://telecontrollo@192.168.1.19/Diagnosi%20energetica"     # la password sta nel Portachiavi
STATO = A.DB.parent / "telecontrollo_stato.json"
# nome nel sistema -> codice. Acquistata/Immessa/Prodotta: contatore generale; gli altri sono sotto-contatori.
CONTATORI = (("Energia Acquistata", "acq"), ("Energia Immessa", "imm"), ("Energia Prodotta", "prod"),
             ("Cap.N.", "uff"), ("Cap.V.", "off"), ("ICEM", "icem"), ("Colon.Ricarica", "col"))
NOMI_FILE = (("Acquistata", "acq"), ("Officina", "off"), ("Uffici", "uff"), ("Wall Box", "col"), ("ICEM", "icem"))
OBBLIGATORI = ("acq", "uff", "off", "col")      # ICEM dal 11/08/2026; Immessa e Prodotta solo dai file giornalieri

SCHEMA = """CREATE TABLE IF NOT EXISTS giornalieri (giorno TEXT NOT NULL, contatore TEXT NOT NULL, kwh REAL NOT NULL,
  fonte TEXT NOT NULL, importato TEXT NOT NULL, PRIMARY KEY (giorno, contatore))"""


def _codice(nome):
    return next((c for k, c in CONTATORI if k in nome), None)


def monta():
    """True se la cartella è leggibile; la monta con le credenziali del Portachiavi se serve."""
    if CARTELLA.is_dir() and any(CARTELLA.iterdir()):
        return True
    subprocess.run(["osascript", "-e", f'mount volume "{URL_SMB}"'], capture_output=True, timeout=60)
    return CARTELLA.is_dir()


def _giorno_xls(valore, datemode):
    import xlrd
    return xlrd.xldate_as_datetime(valore, datemode).date() - timedelta(days=0)


def leggi_xls(percorso):
    """-> {AAAA-MM-GG: {codice: kWh}}. Il giorno è quello della colonna A (23:45 del giorno misurato)."""
    import xlrd
    b = xlrd.open_workbook(str(percorso))
    f = b.sheet_by_index(0)
    nomi = [str(c.value) for c in f.row(1)]
    out = {}
    for r in range(2, f.nrows):
        riga = f.row(r)
        if not isinstance(riga[0].value, float):
            continue
        g = xlrd.xldate_as_datetime(riga[0].value, b.datemode).date().isoformat()
        for i in range(1, len(nomi)):
            c = _codice(nomi[i])
            if c and i < len(riga) and isinstance(riga[i].value, float):
                out.setdefault(g, {})[c] = riga[i].value
    return out


def leggi_csv(percorso):
    codice = next((c for k, c in NOMI_FILE if k in percorso.name), None)
    out = {}
    if not codice:
        return out
    with open(percorso, encoding="latin-1", newline="") as f:
        for r in csv.reader(f, delimiter=";"):
            if r and r[0][:1].isdigit() and len(r) > 3:
                try:
                    g = datetime.strptime(r[0][:10], "%d/%m/%Y").date().isoformat()
                    out.setdefault(g, {})[codice] = float(r[3].replace(",", "."))
                except ValueError:
                    continue
    return out


def _scrivi(c, dati, fonte, sovrascrivi):
    adesso = datetime.now().isoformat(timespec="seconds")
    n = 0
    for g, vv in dati.items():
        for cod, kwh in vv.items():
            if sovrascrivi:
                cur = c.execute("INSERT OR REPLACE INTO giornalieri VALUES (?,?,?,?,?)", (g, cod, kwh, fonte, adesso))
            else:
                cur = c.execute("INSERT OR IGNORE INTO giornalieri VALUES (?,?,?,?,?)", (g, cod, kwh, fonte, adesso))
            n += cur.rowcount
    return n


def importa(csv_storico=True):
    """Importa gli xls giornalieri (hanno la precedenza) e, se csv_storico, i CSV annuali per i giorni mancanti."""
    stato = dict(quando=datetime.now().isoformat(timespec="seconds"), ok=False, errore="", nuovi=0)
    try:
        if not monta():
            raise RuntimeError("cartella «Diagnosi energetica» non raggiungibile")
        A.copia_giornaliera()
        with closing(A._apri(A.DB)) as c, c:
            c.execute(SCHEMA)
            nuovi = 0
            for p in sorted(CARTELLA.glob("SICIET_Energie_24h*.xls")):
                try:
                    nuovi += _scrivi(c, leggi_xls(p), p.name, True)
                except Exception as e:                           # noqa: BLE001
                    stato.setdefault("file_illeggibili", []).append(f"{p.name}: {type(e).__name__}")
            if csv_storico:
                for p in sorted(CARTELLA.glob("Energia *.csv")):
                    nuovi += _scrivi(c, leggi_csv(p), p.name, False)
            stato["nuovi"] = nuovi
            stato.update(_verifica(c))
        stato["ok"] = True
    except Exception as e:                                       # noqa: BLE001
        stato["errore"] = f"{type(e).__name__}: {e}"
    STATO.write_text(json.dumps(stato, ensure_ascii=False, indent=1), encoding="utf-8")
    return stato


def _verifica(c):
    """Ultimo giorno presente e giorni mancanti (dei contatori obbligatori) fino a ieri."""
    righe = c.execute("SELECT giorno, contatore FROM giornalieri").fetchall()
    per_giorno = {}
    for g, k in righe:
        per_giorno.setdefault(g, set()).add(k)
    if not per_giorno:
        return dict(ultimo_giorno="", giorni=0, mancanti=[], in_ritardo=True)
    primo, ultimo = min(per_giorno), max(per_giorno)
    ieri = (date.today() - timedelta(days=1)).isoformat()
    d, mancanti = date.fromisoformat(primo), []
    while d.isoformat() <= ieri:
        g = d.isoformat()
        if not set(OBBLIGATORI) <= per_giorno.get(g, set()):
            mancanti.append(g)
        d += timedelta(days=1)
    return dict(ultimo_giorno=ultimo, giorni=len(per_giorno), mancanti=mancanti[-60:], n_mancanti=len(mancanti), in_ritardo=ultimo < ieri)


if __name__ == "__main__":
    s = importa(csv_storico="--senza-csv" not in sys.argv)
    print(json.dumps(s, ensure_ascii=False))
    sys.exit(0 if s["ok"] else 1)
