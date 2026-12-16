"""Commesse e offerte dall'archivio di Apertura Commessa (SOLA LETTURA: qui non si scrive mai)."""
import json
import sqlite3
from pathlib import Path

from .db import CFG, RADICE


def _db():
    p = (RADICE / CFG["apertura_db"]).resolve()
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def elenco():
    with _db() as c:
        righe = c.execute("SELECT codice, stato, dati, aperta_il FROM schede ORDER BY codice DESC").fetchall()
        n_all = {r[0]: r[1] for r in c.execute("SELECT codice, COUNT(*) FROM allegati GROUP BY codice")}
    out = []
    for r in righe:
        d = json.loads(r["dati"])
        out.append(dict(codice=r["codice"], stato=r["stato"], cliente=d.get("cliente", ""), breve=d.get("breve", ""), capo=d.get("capo", ""),
                        allegati=n_all.get(r["codice"], 0)))
    return out


def scheda(codice):
    with _db() as c:
        r = c.execute("SELECT codice, stato, dati, aperta_il FROM schede WHERE codice=?", (codice,)).fetchone()
        if r is None:
            return None
        all_ = [dict(id=a["id"], nome=a["nome"], tipo=a["tipo"], riga=a["riga"], dimensione=a["dimensione"])
                for a in c.execute("SELECT id, nome, tipo, riga, dimensione FROM allegati WHERE codice=? ORDER BY id", (codice,))]
    d = json.loads(r["dati"])
    docs = d.get("doc") or []
    for a in all_:                                   # a quale riga documenti appartiene l'allegato (Offerta, Contratto, Ordine…)
        a["documento"] = docs[a["riga"]] if isinstance(a["riga"], int) and 0 <= a["riga"] < len(docs) and isinstance(docs[a["riga"]], dict) else {}
    return dict(codice=r["codice"], stato=r["stato"], aperta_il=r["aperta_il"], dati=d, allegati=all_)


def file_allegato(codice, id_):
    """Percorso del file di un allegato di QUELLA commessa, solo se sta dentro la cartella degli allegati."""
    with _db() as c:
        r = c.execute("SELECT nome, file FROM allegati WHERE id=? AND codice=?", (id_, codice)).fetchone()
    if r is None:
        return None
    base = (RADICE / CFG["apertura_allegati"]).resolve()
    p = (base / r["file"]).resolve()
    return (p, r["nome"]) if base in p.parents and p.is_file() else None
