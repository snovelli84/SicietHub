"""Archivio dei POS (SQLite sul Mac mini): un POS per commessa, con revisioni e registro di ogni modifica."""
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
CFG = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))
DB = RADICE / "dati" / "pos.db"
BLOCCO = threading.Lock()
SCHEMA = """
CREATE TABLE IF NOT EXISTS pos (commessa TEXT PRIMARY KEY, dati TEXT NOT NULL, rev INTEGER NOT NULL DEFAULT 0, stato TEXT NOT NULL DEFAULT 'bozza',
  creato_il TEXT, creato_da TEXT, aggiornato_il TEXT, aggiornato_da TEXT);
CREATE TABLE IF NOT EXISTS registro (id INTEGER PRIMARY KEY, quando TEXT NOT NULL, chi TEXT NOT NULL, azione TEXT NOT NULL, commessa TEXT, dettaglio TEXT);
"""


def ora():
    return datetime.now().isoformat(timespec="seconds")


def _c():
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def registra(chi, azione, commessa="", dettaglio=""):
    with BLOCCO, _c() as c:
        c.execute("INSERT INTO registro (quando, chi, azione, commessa, dettaglio) VALUES (?,?,?,?,?)", (ora(), chi, azione, commessa, str(dettaglio)[:500]))


def leggi(commessa):
    with _c() as c:
        r = c.execute("SELECT * FROM pos WHERE commessa=?", (commessa,)).fetchone()
    return dict(commessa=r["commessa"], dati=json.loads(r["dati"]), rev=r["rev"], stato=r["stato"], creato_il=r["creato_il"], creato_da=r["creato_da"],
                aggiornato_il=r["aggiornato_il"], aggiornato_da=r["aggiornato_da"]) if r else None


def elenco():
    with _c() as c:
        return {r["commessa"]: dict(rev=r["rev"], stato=r["stato"], aggiornato_il=r["aggiornato_il"], aggiornato_da=r["aggiornato_da"])
                for r in c.execute("SELECT commessa, rev, stato, aggiornato_il, aggiornato_da FROM pos")}


def salva(commessa, dati, rev_atteso, chi):
    """Salva la bozza. rev_atteso = revisione di archivio che la pagina aveva letto: se è cambiata nel frattempo, rifiuta (due persone insieme)."""
    with BLOCCO, _c() as c:
        r = c.execute("SELECT rev FROM pos WHERE commessa=?", (commessa,)).fetchone()
        if r is None:
            c.execute("INSERT INTO pos (commessa, dati, rev, stato, creato_il, creato_da, aggiornato_il, aggiornato_da) VALUES (?,?,?,?,?,?,?,?)",
                      (commessa, json.dumps(dati, ensure_ascii=False), 1, "bozza", ora(), chi, ora(), chi))
            nuova = 1
        else:
            if r["rev"] != rev_atteso:
                raise ValueError("Il POS è stato modificato da un altro utente: ricarica la pagina.")
            nuova = r["rev"] + 1
            c.execute("UPDATE pos SET dati=?, rev=?, aggiornato_il=?, aggiornato_da=? WHERE commessa=?",
                      (json.dumps(dati, ensure_ascii=False), nuova, ora(), chi, commessa))
        c.execute("INSERT INTO registro (quando, chi, azione, commessa, dettaglio) VALUES (?,?,?,?,?)", (ora(), chi, "salva", commessa, f"archivio rev {nuova}"))
    return nuova
