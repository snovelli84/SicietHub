"""Archivio locale di SICIET Energia (SQLite in data/energia.db): stesse «voci» del servizio Cloudflare
(energia/api/worker.js), più lo storico di ogni modifica e una copia giornaliera del database."""
import json
import sqlite3
import time
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

TIPI = ("mensile", "el", "gas", "fv", "fv30", "acqua", "carbtx", "km", "scheda", "base")
MAX_VOCI, MAX_DATI = 600, int(1.5 * 1024 * 1024)
DB = Path(__file__).resolve().parent / "data" / "energia.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS voci (tipo TEXT NOT NULL, chiave TEXT NOT NULL, dati TEXT NOT NULL, eliminata INTEGER NOT NULL DEFAULT 0,
  operatore TEXT NOT NULL DEFAULT '', quando TEXT NOT NULL, agg INTEGER NOT NULL, PRIMARY KEY (tipo, chiave));
CREATE INDEX IF NOT EXISTS voci_agg ON voci (agg);
CREATE TABLE IF NOT EXISTS storico (id INTEGER PRIMARY KEY, tipo TEXT, chiave TEXT, dati TEXT, eliminata INTEGER,
  operatore TEXT, quando TEXT, postazione TEXT);
"""


def _apri(db):
    db.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(db, timeout=15)
    c.executescript(SCHEMA)
    return c


def _testo(v, massimo):
    if v is None:
        return ""
    if not isinstance(v, (str, int, float)):
        raise ValueError("Dati non validi.")
    v = "".join(" " if ord(ch) < 32 else ch for ch in str(v)).strip()
    if len(v) > massimo:
        raise ValueError("Testo troppo lungo.")
    return v


def _voce(v):
    """(tipo, chiave, dati_json, eliminata) con gli stessi controlli del worker."""
    if not isinstance(v, dict) or v.get("tipo") not in TIPI:
        raise ValueError("Voce non valida.")
    chiave = _testo(v.get("chiave"), 200)
    if not chiave:
        raise ValueError("Voce senza chiave.")
    d = v.get("dati")
    if d is None:
        return v["tipo"], chiave, "null", 1
    if not isinstance(d, (dict, list)):
        raise ValueError("Dati della voce non validi.")
    testo = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    if len(testo) > MAX_DATI:
        raise ValueError("Voce troppo grande.")
    return v["tipo"], chiave, testo, 0


def copia_giornaliera(db=DB):
    """data/copie/energia-AAAA-MM-GG.db: lo stato prima delle modifiche del giorno."""
    if not db.exists():
        return None
    dest = db.parent / "copie" / f"{db.stem}-{date.today().isoformat()}.db"
    if not dest.exists():
        dest.parent.mkdir(exist_ok=True)
        with closing(sqlite3.connect(db)) as a, closing(sqlite3.connect(dest)) as b:
            a.backup(b)
    return dest


def salva(voci, operatore, postazione="", db=DB):
    if not isinstance(voci, list) or not 1 <= len(voci) <= MAX_VOCI:
        raise ValueError(f"Voci non valide (da 1 a {MAX_VOCI} per richiesta).")
    lista = [_voce(v) for v in voci]                    # tutto controllato prima di scrivere
    operatore = _testo(operatore, 100)
    quando = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    agg = int(time.time() * 1000)
    copia_giornaliera(db)
    with closing(_apri(db)) as c, c:
        for tipo, chiave, dati, elim in lista:
            c.execute("INSERT OR REPLACE INTO voci VALUES (?,?,?,?,?,?,?)", (tipo, chiave, dati, elim, operatore, quando, agg))
            c.execute("INSERT INTO storico (tipo, chiave, dati, eliminata, operatore, quando, postazione) VALUES (?,?,?,?,?,?,?)",
                      (tipo, chiave, dati, elim, operatore, quando, postazione))
    return len(lista), agg


def leggi(da=0, db=DB):
    with closing(_apri(db)) as c:
        righe = c.execute("SELECT tipo, chiave, dati, eliminata, operatore, quando FROM voci WHERE agg >= ? ORDER BY agg", (da,)).fetchall()
    return [dict(tipo=t, chiave=k, dati=None if e else json.loads(d), operatore=o, quando=q)
            for t, k, d, e, o, q in righe if da > 0 or not e]
