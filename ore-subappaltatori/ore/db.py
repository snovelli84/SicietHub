"""Ore dei dipendenti dei subappaltatori per commessa e variante. Archivio SQLite, tutte le modifiche registrate."""
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
CFG = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))
DB = RADICE / "data" / "ore.db"
BLOCCO = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS fornitori (id INTEGER PRIMARY KEY, nome TEXT NOT NULL, piva TEXT, mago TEXT, etichetta TEXT);
CREATE TABLE IF NOT EXISTS tariffe (commessa TEXT NOT NULL, fornitore_id INTEGER NOT NULL, tariffa REAL NOT NULL, nota TEXT, PRIMARY KEY (commessa, fornitore_id));
CREATE TABLE IF NOT EXISTS varianti (commessa TEXT NOT NULL, codice TEXT NOT NULL, cliente TEXT, jobs TEXT, ordine INTEGER, PRIMARY KEY (commessa, codice));
CREATE TABLE IF NOT EXISTS persone (id INTEGER PRIMARY KEY, fornitore_id INTEGER NOT NULL, cognome TEXT NOT NULL, nome TEXT NOT NULL, qualifica TEXT, attivo INTEGER DEFAULT 1,
  UNIQUE (fornitore_id, cognome, nome));
CREATE TABLE IF NOT EXISTS ore (commessa TEXT NOT NULL, mese TEXT NOT NULL, persona_id INTEGER NOT NULL, variante TEXT NOT NULL, ore REAL NOT NULL,
  PRIMARY KEY (commessa, mese, persona_id, variante));
CREATE TABLE IF NOT EXISTS ore_giorno (commessa TEXT NOT NULL, giorno TEXT NOT NULL, persona_id INTEGER NOT NULL, variante TEXT NOT NULL, ore REAL NOT NULL,
  PRIMARY KEY (commessa, giorno, persona_id, variante));
CREATE TABLE IF NOT EXISTS mesi (commessa TEXT NOT NULL, mese TEXT NOT NULL, stato TEXT NOT NULL DEFAULT 'aperto', chi TEXT, quando TEXT, PRIMARY KEY (commessa, mese));
CREATE TABLE IF NOT EXISTS mail (id INTEGER PRIMARY KEY, quando TEXT, commessa TEXT, mese TEXT, fornitore_id INTEGER, a TEXT, oggetto TEXT, corpo TEXT, esito TEXT);
CREATE TABLE IF NOT EXISTS registro (id INTEGER PRIMARY KEY, quando TEXT NOT NULL, chi TEXT NOT NULL, azione TEXT NOT NULL, commessa TEXT, mese TEXT, dettaglio TEXT);
"""


def ora():
    return datetime.now().isoformat(timespec="seconds")


def conn():
    DB.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    if not c.execute("SELECT 1 FROM fornitori LIMIT 1").fetchone():
        for f in CFG["fornitori_iniziali"]:
            c.execute("INSERT INTO fornitori (nome, piva, mago, etichetta) VALUES (?,?,?,?)", (f["nome"], f["piva"], f["mago"], f["etichetta"]))
            fid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            for com in CFG["commesse"]:
                c.execute("INSERT OR IGNORE INTO tariffe VALUES (?,?,?,?)", (com, fid, CFG["tariffa_oraria_predefinita"], "predefinita"))
        c.commit()
    return c


def log(c, chi, azione, commessa=None, mese=None, dettaglio=None):
    c.execute("INSERT INTO registro (quando, chi, azione, commessa, mese, dettaglio) VALUES (?,?,?,?,?,?)", (ora(), chi, azione, commessa, mese, dettaglio))


def stato_mese(c, commessa, mese):
    r = c.execute("SELECT * FROM mesi WHERE commessa=? AND mese=?", (commessa, mese)).fetchone()
    return dict(r) if r else dict(commessa=commessa, mese=mese, stato="aperto", chi=None, quando=None)


COMMESSE_JSON = RADICE.parent / "dashboard-commesse" / "dist" / "ia" / "commesse.json"


def _parole(x):
    import unicodedata
    return sorted(unicodedata.normalize("NFKD", x or "").encode("ascii", "ignore").decode().lower().replace("'", " ").split())


def capi_di(commessa):
    """Capi commessa (da SICIET Commesse) della commessa o delle sue varianti."""
    try:
        d = json.loads(COMMESSE_JSON.read_text(encoding="utf-8"))["commesse"]
    except (OSError, ValueError, KeyError):
        return []
    return [c for r in d if r["codice"] == commessa for c in (r.get("capi") or [r.get("capo")]) if c]


def commesse_di(nome):
    """Le commesse abilitate di cui `nome` è capo; nome None = tutte (Direzione, Amministrazione, prova locale)."""
    if nome is None:
        return list(CFG["commesse"])
    return [c for c in CFG["commesse"] if any(_parole(x) == _parole(nome) for x in capi_di(c))]


def verifica_commessa(commessa):
    if commessa not in CFG["commesse"]:
        raise ValueError("commessa non abilitata")


def scheda(commessa, mese):
    verifica_commessa(commessa)
    with conn() as c:
        varianti = [dict(r) for r in c.execute("SELECT * FROM varianti WHERE commessa=? ORDER BY ordine, codice", (commessa,))]
        tar = {r["fornitore_id"]: r["tariffa"] for r in c.execute("SELECT * FROM tariffe WHERE commessa=?", (commessa,))}
        ore = {}
        for r in c.execute("SELECT persona_id, variante, ore FROM ore WHERE commessa=? AND mese=?", (commessa, mese)):
            ore.setdefault(r["persona_id"], {})[r["variante"]] = r["ore"]
        forn = []
        for f in c.execute("SELECT * FROM fornitori ORDER BY nome"):
            if f["id"] not in tar:
                continue
            persone = []
            for p in c.execute("SELECT * FROM persone WHERE fornitore_id=? AND (attivo=1 OR id IN (SELECT persona_id FROM ore WHERE commessa=? AND mese=?)) ORDER BY cognome, nome", (f["id"], commessa, mese)):
                o = ore.get(p["id"], {})
                persone.append(dict(id=p["id"], cognome=p["cognome"], nome=p["nome"], qualifica=p["qualifica"], attivo=p["attivo"], ore=o, totale=round(sum(o.values()), 2)))
            per_var = {v["codice"]: round(sum(p["ore"].get(v["codice"], 0) for p in persone), 2) for v in varianti}
            t = tar[f["id"]]
            forn.append(dict(id=f["id"], nome=f["nome"], piva=f["piva"], mago=f["mago"], tariffa=t, persone=persone, ore_varianti=per_var,
                             importi={k: round(v * t, 2) for k, v in per_var.items()}, ore_totali=round(sum(per_var.values()), 2),
                             importo=round(sum(per_var.values()) * t, 2)))
        reg = [dict(r) for r in c.execute("SELECT quando, chi, azione, dettaglio FROM registro WHERE commessa=? AND (mese=? OR mese IS NULL) ORDER BY id DESC LIMIT 40", (commessa, mese))]
        mesi = [r[0] for r in c.execute("SELECT DISTINCT mese FROM ore WHERE commessa=? ORDER BY mese DESC", (commessa,))]
        mails = [dict(r) for r in c.execute("SELECT id, quando, fornitore_id, a, oggetto, esito FROM mail WHERE commessa=? AND mese=? ORDER BY id DESC", (commessa, mese))]
        giorni = {}
        for r in c.execute("SELECT giorno, persona_id, variante, ore FROM ore_giorno WHERE commessa=? AND giorno LIKE ?", (commessa, mese + "-%")):
            giorni.setdefault(r["giorno"][8:], {}).setdefault(str(r["persona_id"]), {})[r["variante"]] = r["ore"]
        return dict(commessa=commessa, mese=mese, giorni=giorni, ha_giorni=bool(giorni), varianti=varianti, fornitori=forn, stato=stato_mese(c, commessa, mese), registro=reg, mesi_con_dati=mesi, mail=mails)


def _aperto(c, commessa, mese):
    if stato_mese(c, commessa, mese)["stato"] == "confermato":
        raise ValueError("il mese è confermato: riaprilo per modificare")


def imposta_ore(commessa, mese, persona_id, variante, valore, chi):
    verifica_commessa(commessa)
    with BLOCCO, conn() as c:
        _aperto(c, commessa, mese)
        if c.execute("SELECT 1 FROM ore_giorno WHERE commessa=? AND giorno LIKE ? LIMIT 1", (commessa, mese + "-%")).fetchone():
            raise ValueError("il mese si compila giorno per giorno: il totale è la somma dei giorni")
        if not c.execute("SELECT 1 FROM varianti WHERE commessa=? AND codice=?", (commessa, variante)).fetchone():
            raise ValueError("variante sconosciuta")
        valore = round(float(valore or 0), 2)
        if not 0 <= valore <= 744:
            raise ValueError("ore non valide")
        prima = c.execute("SELECT ore FROM ore WHERE commessa=? AND mese=? AND persona_id=? AND variante=?", (commessa, mese, persona_id, variante)).fetchone()
        if valore == 0:
            c.execute("DELETE FROM ore WHERE commessa=? AND mese=? AND persona_id=? AND variante=?", (commessa, mese, persona_id, variante))
        else:
            c.execute("INSERT OR REPLACE INTO ore VALUES (?,?,?,?,?)", (commessa, mese, persona_id, variante, valore))
        p = c.execute("SELECT cognome, nome FROM persone WHERE id=?", (persona_id,)).fetchone()
        log(c, chi, "ore", commessa, mese, f"{p['cognome']} {p['nome']} {variante}: {prima['ore'] if prima else 0} -> {valore}")


def ricalcola_mese(c, commessa, mese, persona_id, variante):
    """Il totale del mese di una persona su una variante è la somma dei suoi giorni."""
    t = c.execute("SELECT SUM(ore) FROM ore_giorno WHERE commessa=? AND giorno LIKE ? AND persona_id=? AND variante=?", (commessa, mese + "-%", persona_id, variante)).fetchone()[0]
    c.execute("DELETE FROM ore WHERE commessa=? AND mese=? AND persona_id=? AND variante=?", (commessa, mese, persona_id, variante))
    if t:
        c.execute("INSERT INTO ore VALUES (?,?,?,?,?)", (commessa, mese, persona_id, variante, round(t, 2)))


def imposta_ore_giorno(commessa, giorno, persona_id, variante, valore, chi):
    verifica_commessa(commessa)
    try:
        datetime.strptime(giorno, "%Y-%m-%d")
    except ValueError:
        raise ValueError("giorno non valido")
    mese = giorno[:7]
    with BLOCCO, conn() as c:
        _aperto(c, commessa, mese)
        if not c.execute("SELECT 1 FROM varianti WHERE commessa=? AND codice=?", (commessa, variante)).fetchone():
            raise ValueError("variante sconosciuta")
        if not c.execute("SELECT 1 FROM ore_giorno WHERE commessa=? AND giorno LIKE ? LIMIT 1", (commessa, mese + "-%")).fetchone() \
                and c.execute("SELECT 1 FROM ore WHERE commessa=? AND mese=? LIMIT 1", (commessa, mese)).fetchone():
            raise ValueError("questo mese ha solo i totali (caricati senza i giorni): importa il file Excel con i fogli dei giorni")
        valore = round(float(valore or 0), 2)
        if not 0 <= valore <= 24:
            raise ValueError("le ore di un giorno vanno da 0 a 24")
        prima = c.execute("SELECT ore FROM ore_giorno WHERE commessa=? AND giorno=? AND persona_id=? AND variante=?", (commessa, giorno, persona_id, variante)).fetchone()
        if valore == 0:
            c.execute("DELETE FROM ore_giorno WHERE commessa=? AND giorno=? AND persona_id=? AND variante=?", (commessa, giorno, persona_id, variante))
        else:
            tot = c.execute("SELECT COALESCE(SUM(ore),0) FROM ore_giorno WHERE commessa=? AND giorno=? AND persona_id=? AND variante<>?", (commessa, giorno, persona_id, variante)).fetchone()[0]
            if tot + valore > 24:
                raise ValueError("la persona supera le 24 ore nel giorno")
            c.execute("INSERT OR REPLACE INTO ore_giorno VALUES (?,?,?,?,?)", (commessa, giorno, persona_id, variante, valore))
        ricalcola_mese(c, commessa, mese, persona_id, variante)
        p = c.execute("SELECT cognome, nome FROM persone WHERE id=?", (persona_id,)).fetchone()
        log(c, chi, "ore giorno", commessa, mese, f"{giorno} {p['cognome']} {p['nome']} {variante}: {prima['ore'] if prima else 0} -> {valore}")


def aggiungi_persona(fornitore_id, cognome, nome, qualifica, commessa, chi):
    verifica_commessa(commessa)
    cognome, nome = " ".join(cognome.split()).upper(), " ".join(nome.split()).upper()
    if not cognome or not nome:
        raise ValueError("servono cognome e nome")
    with BLOCCO, conn() as c:
        c.execute("INSERT OR IGNORE INTO persone (fornitore_id, cognome, nome, qualifica) VALUES (?,?,?,?)", (fornitore_id, cognome, nome, (qualifica or "").upper()))
        c.execute("UPDATE persone SET attivo=1 WHERE fornitore_id=? AND cognome=? AND nome=?", (fornitore_id, cognome, nome))
        log(c, chi, "persona+", commessa, None, f"{cognome} {nome} ({qualifica or ''})")


def togli_persona(persona_id, commessa, chi):
    with BLOCCO, conn() as c:
        p = c.execute("SELECT cognome, nome FROM persone WHERE id=?", (persona_id,)).fetchone()
        if not p:
            raise ValueError("persona non trovata")
        c.execute("UPDATE persone SET attivo=0 WHERE id=?", (persona_id,))
        log(c, chi, "persona-", commessa, None, f"{p['cognome']} {p['nome']} non più attivo (le ore già inserite restano)")


def imposta_tariffa(commessa, fornitore_id, tariffa, chi):
    verifica_commessa(commessa)
    t = round(float(tariffa), 2)
    if not 0 < t < 1000:
        raise ValueError("tariffa non valida")
    with BLOCCO, conn() as c:
        c.execute("INSERT OR REPLACE INTO tariffe VALUES (?,?,?,?)", (commessa, fornitore_id, t, f"impostata da {chi}"))
        log(c, chi, "tariffa", commessa, None, f"fornitore {fornitore_id}: {t} €/h")


def nuovo_fornitore(commessa, nome, piva, mago, tariffa, chi):
    verifica_commessa(commessa)
    if not nome.strip():
        raise ValueError("serve il nome del fornitore")
    with BLOCCO, conn() as c:
        c.execute("INSERT INTO fornitori (nome, piva, mago, etichetta) VALUES (?,?,?,?)", (nome.strip(), (piva or "").strip().upper(), (mago or "").strip(), nome.strip()[:20].upper()))
        fid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.execute("INSERT INTO tariffe VALUES (?,?,?,?)", (commessa, fid, float(tariffa or CFG["tariffa_oraria_predefinita"]), f"inserita da {chi}"))
        log(c, chi, "fornitore+", commessa, None, nome.strip())
        return fid


def aggiungi_variante(commessa, codice, cliente, chi):
    verifica_commessa(commessa)
    codice = codice.strip().upper()
    if not codice.startswith(commessa):
        raise ValueError(f"il codice deve iniziare con {commessa}")
    with BLOCCO, conn() as c:
        n = c.execute("SELECT COALESCE(MAX(ordine),0)+1 FROM varianti WHERE commessa=?", (commessa,)).fetchone()[0]
        c.execute("INSERT OR IGNORE INTO varianti VALUES (?,?,?,?,?)", (commessa, codice, (cliente or "").strip(), "", n))
        log(c, chi, "variante+", commessa, None, f"{codice} {cliente or ''}")


def per_pagamenti(piva, mese=None):
    """Ore confermate per un fornitore (partita IVA): servono a Pagamenti per controllare le fatture."""
    with conn() as c:
        f = c.execute("SELECT * FROM fornitori WHERE piva=?", (piva,)).fetchone()
        if not f:
            return []
        out = []
        for m in c.execute("SELECT * FROM mesi WHERE stato='confermato' AND (? IS NULL OR mese=?) ORDER BY mese", (mese, mese)):
            t = c.execute("SELECT tariffa FROM tariffe WHERE commessa=? AND fornitore_id=?", (m["commessa"], f["id"])).fetchone()
            if not t:
                continue
            righe = c.execute("SELECT o.variante, SUM(o.ore) h FROM ore o JOIN persone p ON p.id=o.persona_id WHERE o.commessa=? AND o.mese=? AND p.fornitore_id=? GROUP BY o.variante",
                              (m["commessa"], m["mese"], f["id"])).fetchall()
            pers = [dict(r) for r in c.execute("SELECT DISTINCT p.cognome, p.nome FROM ore o JOIN persone p ON p.id=o.persona_id WHERE o.commessa=? AND o.mese=? AND p.fornitore_id=? ORDER BY 1,2", (m["commessa"], m["mese"], f["id"]))]
            if righe:
                out.append(dict(commessa=m["commessa"], mese=m["mese"], tariffa=t["tariffa"], confermato_da=m["chi"], confermato_il=m["quando"],
                                varianti={r["variante"]: dict(ore=r["h"], importo=round(r["h"] * t["tariffa"], 2)) for r in righe},
                                importo=round(sum(r["h"] for r in righe) * t["tariffa"], 2), persone=pers))
        return out


MESI_IT = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]


def da_confermare(commesse, oggi=None):
    """Mesi chiusi (prima di quello in corso) con ore inserite e non ancora confermati, per le commesse date: servono all'ordine agli acquisti."""
    mese_ora = (oggi or datetime.now()).strftime("%Y-%m")
    out = []
    with conn() as c:
        for com in commesse:
            for r in c.execute("SELECT DISTINCT o.mese FROM ore o WHERE o.commessa=? AND o.mese<? AND NOT EXISTS "
                               "(SELECT 1 FROM mesi m WHERE m.commessa=o.commessa AND m.mese=o.mese AND m.stato='confermato') ORDER BY o.mese", (com, mese_ora)):
                out.append((com, r[0]))
    return out
