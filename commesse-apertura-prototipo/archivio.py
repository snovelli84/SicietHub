"""Archivio delle schede di apertura commessa: SQLite sul Mac mini, con registro delle modifiche e copie di sicurezza.
Qui non si crea nulla sul file server: le richieste «in coda» le legge, più avanti, lo script del server."""
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
from pathlib import Path

QUI = Path(__file__).resolve().parent
DATI = Path(os.environ.get("SICIET_APERTURA_DATI") or QUI / "dati-locali")
CODICE = re.compile(r"S\d{4}[A-Z]{0,4}\d{0,3}")
STATI = ("bozza", "in_coda", "creata", "errore", "gia_aperta")      # gia_aperta: gestita col vecchio sistema, non da aprire
PREDEFINITA = dict(cliente="", breve="", ordine="", capo="", lavoro="", doc=[], offerta="", commerciale="", elettrico="", meccanico="",
                   team=[], cloud=[], cloud_persone=[], varianti="")
CAMPI_TEAM = ("team", "cloud", "cloud_persone")                      # quello che può cambiare il capo commessa


def _db(percorso=None):
    p = Path(percorso) if percorso else DATI / "apertura.db"
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    c = sqlite3.connect(p, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE IF NOT EXISTS schede(codice TEXT PRIMARY KEY, dati TEXT NOT NULL, stato TEXT NOT NULL DEFAULT 'bozza',
            rev INTEGER NOT NULL DEFAULT 0, team_rev INTEGER NOT NULL DEFAULT 0, esito TEXT NOT NULL DEFAULT '',
            aperta_il TEXT, aperta_da TEXT, aggiornata_il TEXT, aggiornata_da TEXT);
        CREATE TABLE IF NOT EXISTS eventi(id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT NOT NULL, chi TEXT NOT NULL,
            codice TEXT, azione TEXT NOT NULL, dettaglio TEXT);
        CREATE TABLE IF NOT EXISTS allegati(id INTEGER PRIMARY KEY AUTOINCREMENT, codice TEXT NOT NULL, nome TEXT NOT NULL, tipo TEXT NOT NULL DEFAULT '',
            file TEXT NOT NULL, dimensione INTEGER NOT NULL, caricato_il TEXT NOT NULL, caricato_da TEXT NOT NULL DEFAULT '', copiato_il TEXT, copiato_in TEXT);
        CREATE INDEX IF NOT EXISTS allegati_codice ON allegati(codice);""")
    if "team_stato" not in [r[1] for r in c.execute("PRAGMA table_info(schede)")]:
        c.execute("ALTER TABLE schede ADD COLUMN team_stato TEXT NOT NULL DEFAULT ''")
    if "cloud_rev" not in [r[1] for r in c.execute("PRAGMA table_info(schede)")]:
        c.execute("ALTER TABLE schede ADD COLUMN cloud_rev INTEGER NOT NULL DEFAULT 0")
        c.execute("ALTER TABLE schede ADD COLUMN cloud_esito TEXT NOT NULL DEFAULT ''")
    if "riga" not in [r[1] for r in c.execute("PRAGMA table_info(allegati)")]:
        c.execute("ALTER TABLE allegati ADD COLUMN riga INTEGER")      # riga della tabella documenti del verbale a cui appartiene
        c.execute("UPDATE allegati SET riga=0 WHERE riga IS NULL")
    return c


def _ora():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _riga(r):
    d = dict(PREDEFINITA, **json.loads(r["dati"]))
    return dict(codice=r["codice"], dati=d, stato=r["stato"], rev=r["rev"], team_rev=r["team_rev"], cloud_rev=r["cloud_rev"], cloud_esito=r["cloud_esito"], team_stato=json.loads(r["team_stato"] or "{}"), esito=r["esito"],
                aperta_il=r["aperta_il"], aperta_da=r["aperta_da"], aggiornata_il=r["aggiornata_il"], aggiornata_da=r["aggiornata_da"])


def leggi(codice, db=None):
    with _db(db) as c:
        r = c.execute("SELECT * FROM schede WHERE codice=?", (codice,)).fetchone()
    return _riga(r) if r else None


def elenco(db=None):
    with _db(db) as c:
        return [_riga(r) for r in c.execute("SELECT * FROM schede ORDER BY codice")]


def _evento(c, chi, codice, azione, dettaglio=""):
    c.execute("INSERT INTO eventi(quando, chi, codice, azione, dettaglio) VALUES (?,?,?,?,?)", (_ora(), chi, codice, azione, dettaglio))


def _pulisci_team(team):
    out, visti = [], set()
    for x in team or []:
        p = str(x.get("p", "")).strip().upper()[:80]
        if p and p not in visti:
            visti.add(p)
            out.append(dict(p=p, a="R" if x.get("a") == "R" else "RW", eco=bool(x.get("eco"))))
    return out


CARTELLA_CLOUD = re.compile(r"\d\d_[A-Za-z0-9_]{1,30}")
EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]{1,200}\.[A-Za-z]{2,}")


def _pulisci_cloud(cartelle):
    out = []
    for n in cartelle or []:
        n = str(n).strip()
        if CARTELLA_CLOUD.fullmatch(n) and n not in out:
            out.append(n)
    return sorted(out)


def _pulisci_persone_cloud(persone):
    """Chi vede la copia su SharePoint, per e-mail (colleghi interni o ospiti esterni). Sola lettura; carica solo in Da_Cantiere."""
    out, visti = [], set()
    for x in persone or []:
        e = str(x.get("email", "")).strip().lower()
        if EMAIL.fullmatch(e) and e not in visti:
            visti.add(e)
            out.append(dict(email=e, nome=str(x.get("nome", "")).strip()[:80], carica=bool(x.get("carica", True))))
    return out


def salva(codice, nuovi, chi, amministratore, db=None):
    """Amministrazione e Direzione: tutta la scheda. Capo commessa: solo il team (e solo della sua commessa: lo controlla il chiamante)."""
    if not CODICE.fullmatch(codice):
        raise ValueError("codice commessa non valido")
    with _db(db) as c:
        r = c.execute("SELECT * FROM schede WHERE codice=?", (codice,)).fetchone()
        vecchia = _riga(r) if r else dict(dati=dict(PREDEFINITA), stato="bozza", team_rev=0)
        dati = dict(vecchia["dati"])
        if amministratore:
            for k in PREDEFINITA:
                if k in nuovi:
                    dati[k] = nuovi[k]
        else:
            for k in CAMPI_TEAM:
                if k in nuovi:
                    dati[k] = nuovi[k]
        dati["team"] = _pulisci_team(dati.get("team"))
        dati["cloud"] = _pulisci_cloud(dati.get("cloud"))
        dati["cloud_persone"] = _pulisci_persone_cloud(dati.get("cloud_persone"))
        dati["cloud_avvisati"] = [e for e in dati.get("cloud_avvisati", []) if e in {x["email"] for x in dati["cloud_persone"]}]
        cambiato_team = dati["team"] != vecchia["dati"].get("team", [])
        cambiato_cloud = (dati["cloud"], dati["cloud_persone"]) != (vecchia["dati"].get("cloud", []), vecchia["dati"].get("cloud_persone", []))
        team_rev = vecchia["team_rev"] + (1 if cambiato_team else 0)
        cloud_rev = vecchia.get("cloud_rev", 0) + (1 if cambiato_cloud else 0)
        c.execute("INSERT INTO schede(codice, dati, stato, team_rev, cloud_rev, aggiornata_il, aggiornata_da) VALUES (?,?,?,?,?,?,?) "
                  "ON CONFLICT(codice) DO UPDATE SET dati=excluded.dati, team_rev=excluded.team_rev, cloud_rev=excluded.cloud_rev, "
                  "aggiornata_il=excluded.aggiornata_il, aggiornata_da=excluded.aggiornata_da",
                  (codice, json.dumps(dati, ensure_ascii=False), vecchia["stato"], team_rev, cloud_rev, _ora(), chi))
        if cambiato_cloud:
            _evento(c, chi, codice, "cloud", "cartelle: " + (", ".join(dati["cloud"]) or "nessuna") + " · persone: " + (", ".join(x["email"] for x in dati["cloud_persone"]) or "nessuna"))
        _evento(c, chi, codice, "team" if (cambiato_team and not amministratore) else "scheda",
                "team: " + ", ".join(f"{x['p']} {x['a']}{'+eco' if x['eco'] else ''}" for x in dati["team"]) if cambiato_team else "")
    return leggi(codice, db)


def manca(dati, variante):
    """Che cosa impedisce l'apertura (le stesse regole dello script del server)."""
    m = []
    if not str(dati.get("cliente", "")).strip():
        m.append("cliente")
    if not variante and not str(dati.get("breve", "")).strip():
        m.append("descrizione breve")
    if not str(dati.get("capo", "")).strip():
        m.append("capo commessa")
    return m


def apri(codice, variante, chi, db=None, riga=""):
    """Mette la commessa «in coda per la creazione». Se era già aperta, solo una nuova revisione del verbale.
    Una VARIANTE non ha un verbale suo: va aggiunta a quello della commessa madre (che deve essere nel nuovo sistema),
    e se la madre è già stata creata il suo verbale passa a una nuova revisione."""
    s = leggi(codice, db)
    if not s:
        raise ValueError("scheda non salvata")
    m = manca(s["dati"], variante)
    if m:
        raise ValueError("manca: " + ", ".join(m))
    madre = None
    if variante:
        madre = leggi(re.match(r"S\d{4}", codice)[0], db)
        if not madre or madre["stato"] not in ("in_coda", "creata"):
            raise ValueError("la commessa madre non è nel nuovo sistema: apri prima la madre (se è una commessa già aperta col vecchio sistema, la variante si apre col vecchio sistema)")
    with _db(db) as c:
        gia = s["stato"] in ("in_coda", "creata")
        c.execute("UPDATE schede SET stato=?, rev=?, aperta_il=?, aperta_da=?, esito='' WHERE codice=?",
                  ("creata" if s["stato"] == "creata" else "in_coda", s["rev"] + 1 if gia else 0, _ora(), chi, codice))
        _evento(c, chi, codice, "nuova revisione del verbale" if gia and not variante else "apertura richiesta")
        if variante and not gia:
            righe = [x for x in str(madre["dati"].get("varianti", "")).splitlines() if x.strip()]
            if not any(x.split()[0].upper() == codice for x in righe):
                righe.append((riga or codice).strip())
                madre["dati"]["varianti"] = "\n".join(righe)
                nuova_rev = madre["rev"] + 1 if madre["stato"] == "creata" else madre["rev"]
                c.execute("UPDATE schede SET dati=?, rev=?, aggiornata_il=?, aggiornata_da=? WHERE codice=?",
                          (json.dumps(madre["dati"], ensure_ascii=False), nuova_rev, _ora(), chi, madre["codice"]))
                _evento(c, chi, madre["codice"], "variante aggiunta al verbale",
                        f"{codice}" + (f" · nuova revisione {nuova_rev}" if nuova_rev != madre["rev"] else ""))
    return leggi(codice, db)


def segna_gia_aperta(codice, si, chi, db=None):
    """Una commessa già sistemata fuori dal nuovo sistema: sparisce da «da aprire». Con si=False torna in bozza."""
    if not CODICE.fullmatch(codice):
        raise ValueError("codice commessa non valido")
    with _db(db) as c:
        r = c.execute("SELECT stato FROM schede WHERE codice=?", (codice,)).fetchone()
        if r and r["stato"] in ("in_coda", "creata"):
            raise ValueError("la commessa è già stata aperta dal nuovo sistema")
        if si:
            c.execute("INSERT INTO schede(codice, dati, stato, aggiornata_il, aggiornata_da) VALUES (?,?,?,?,?) "
                      "ON CONFLICT(codice) DO UPDATE SET stato='gia_aperta', aggiornata_il=excluded.aggiornata_il, aggiornata_da=excluded.aggiornata_da",
                      (codice, json.dumps(PREDEFINITA), "gia_aperta", _ora(), chi))
        elif r:
            c.execute("UPDATE schede SET stato='bozza' WHERE codice=? AND stato='gia_aperta'", (codice,))
        _evento(c, chi, codice, "segnata già aperta" if si else "rimessa da aprire")
    return leggi(codice, db)


def esito(codice, stato, testo, chi="script", db=None):
    if stato not in ("creata", "errore"):
        raise ValueError("stato non valido")
    with _db(db) as c:
        n = c.execute("UPDATE schede SET stato=?, esito=? WHERE codice=? AND stato IN ('in_coda','creata','errore')",
                      (stato, testo[:500], codice)).rowcount
        if not n:
            raise ValueError("richiesta sconosciuta")
        _evento(c, chi, codice, "esito " + stato, testo[:500])


def adotta(codice, chi, capo, team, db=None):
    """Mette in coda l'ADOZIONE di una commessa aperta col vecchio sistema: lo script non crea nulla, trova cartella e gruppi
    esistenti e risponde con la cartella e l'ultima revisione del verbale. La scheda parte dal team che c'è già nel dominio,
    così la prima modifica al team non cancella nessuno. capo: nome; team: [{p, a, eco}]."""
    if not re.fullmatch(r"S\d{4,5}", codice):
        raise ValueError("si adottano le commesse principali (le varianti restano al vecchio sistema)")
    with _db(db) as c:
        r = c.execute("SELECT * FROM schede WHERE codice=?", (codice,)).fetchone()
        if r and r["stato"] in ("in_coda", "creata"):
            raise ValueError("la commessa è già nel nuovo sistema")
        dati = dict(PREDEFINITA, **json.loads(r["dati"])) if r else dict(PREDEFINITA)
        if not dati.get("capo"):
            dati["capo"] = capo or ""
        if not dati.get("team"):
            dati["team"] = _pulisci_team(team)
        dati["adotta"] = True
        c.execute("INSERT INTO schede(codice, dati, stato, aperta_il, aperta_da, aggiornata_il, aggiornata_da) VALUES (?,?,?,?,?,?,?) "
                  "ON CONFLICT(codice) DO UPDATE SET dati=excluded.dati, stato='in_coda', esito='', aperta_il=excluded.aperta_il, "
                  "aperta_da=excluded.aperta_da, aggiornata_il=excluded.aggiornata_il, aggiornata_da=excluded.aggiornata_da",
                  (codice, json.dumps(dati, ensure_ascii=False), "in_coda", _ora(), chi, _ora(), chi))
        _evento(c, chi, codice, "adozione richiesta", f"capo {dati['capo']}; team di {len(dati['team'])} persone dal dominio")
    return leggi(codice, db)


def esito_adozione(codice, nome, rev_base, chi="script", db=None):
    """Lo script ha trovato la cartella: la commessa risulta «creata» e la prossima revisione sarà rev_base + 1."""
    with _db(db) as c:
        r = c.execute("SELECT dati FROM schede WHERE codice=? AND stato IN ('in_coda','errore')", (codice,)).fetchone()
        if not r:
            raise ValueError("nessuna adozione in corso")
        dati = json.loads(r["dati"])
        dati.pop("adotta", None)
        dati["adottata"] = True
        c.execute("UPDATE schede SET stato='creata', rev=?, dati=?, esito=? WHERE codice=?",
                  (int(rev_base), json.dumps(dati, ensure_ascii=False), ("Adottata: " + str(nome))[:500], codice))
        _evento(c, chi, codice, "adozione completata", f"{nome}; ultima revisione del verbale: {rev_base if int(rev_base) >= 0 else 'nessuna'}")


def esito_team(codice, rev, presi, mancanti, chi="script", db=None):
    """Lo script del server dice quali persone del team ha messo nei gruppi (presi) e quali non ha trovato nel dominio."""
    stato = dict(rev=int(rev), presi=sorted(set(map(str, presi))), mancanti=sorted(set(map(str, mancanti))), il=_ora())
    with _db(db) as c:
        n = c.execute("UPDATE schede SET team_stato=? WHERE codice=?", (json.dumps(stato, ensure_ascii=False), codice)).rowcount
        if not n:
            raise ValueError("richiesta sconosciuta")
        _evento(c, chi, codice, "team preso in carico", f"{len(stato['presi'])} nei gruppi" + (f"; non trovati: {', '.join(stato['mancanti'])}" if stato["mancanti"] else ""))


def togli_riga_documenti(codice, riga, chi, db=None):
    """Toglie una riga della tabella documenti: gli allegati non ancora copiati si cancellano, quelli già in 01_Amm restano
    registrati senza riga; le righe successive scalano di uno."""
    da_cancellare = []
    with _db(db) as c:
        for r in c.execute("SELECT * FROM allegati WHERE codice=? AND riga=?", (codice, riga)).fetchall():
            if r["copiato_il"]:
                c.execute("UPDATE allegati SET riga=NULL WHERE id=?", (r["id"],))
            else:
                c.execute("DELETE FROM allegati WHERE id=?", (r["id"],))
                da_cancellare.append(r["file"])
        c.execute("UPDATE allegati SET riga=riga-1 WHERE codice=? AND riga>?", (codice, riga))
        _evento(c, chi, codice, "riga documenti tolta", f"riga {riga + 1}")
    for f in da_cancellare:
        try:
            (DATI / "allegati" / f).unlink()
        except OSError:
            pass


def esito_cloud(codice, testo, chi="script", db=None):
    with _db(db) as c:
        n = c.execute("UPDATE schede SET cloud_esito=? WHERE codice=?", (str(testo)[:500], codice)).rowcount
        if not n:
            raise ValueError("richiesta sconosciuta")
        _evento(c, chi, codice, "esito cloud", str(testo)[:500])


def richieste(db=None):
    """Quello che lo script del server deve fare: commesse in coda, in errore (si riprovano) e team cambiati dopo la creazione.
    Ogni richiesta porta anche l'elenco dei documenti allegati, da mettere in 01_Amm."""
    out = [s for s in elenco(db) if s["stato"] in ("in_coda", "creata", "errore")]
    for s in out:
        s["allegati"] = allegati_di(s["codice"], db)
    return out


# ---------- documenti allegati (offerte, ordini…): finiscono in 01_Amm della commessa ----------
ESTENSIONI = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".xlsm", ".csv", ".txt", ".odt", ".ods", ".rtf", ".msg", ".eml", ".zip", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".p7m", ".dwg"}
TIPI_DOC = ("Offerta", "Ordine", "Contratto", "Lettera d'incarico", "Altro")
MAX_ALLEGATO = 50 * 1024 * 1024


def nome_sicuro(nome):
    base = os.path.basename(str(nome).replace("\\", "/"))
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base, flags=re.U).strip(" .")
    return base[:120] or "documento"


def _vista(r, docs=None):
    riga = r["riga"]
    tipo = r["tipo"]
    if docs is not None and riga is not None and riga < len(docs):        # il tipo è quello scritto nella riga del verbale
        tipo = re.sub(r"[^\w '’.-]", "", str(docs[riga].get("tipo") or ""), flags=re.U).strip()[:30]
    return dict(id=r["id"], riga=riga, nome=r["nome"], tipo=tipo, dimensione=r["dimensione"], caricato_il=r["caricato_il"], caricato_da=r["caricato_da"],
                copiato_il=r["copiato_il"], copiato_in=r["copiato_in"])


def allegati_di(codice, db=None):
    with _db(db) as c:
        sc = c.execute("SELECT dati FROM schede WHERE codice=?", (codice,)).fetchone()
        docs = (json.loads(sc["dati"]).get("doc") or []) if sc else []
        return [_vista(r, docs) for r in c.execute("SELECT * FROM allegati WHERE codice=? ORDER BY riga, id", (codice,))]


def aggiungi_allegato(codice, nome, riga, dati, chi, db=None):
    """riga: posizione nella tabella documenti del verbale (0 = prima riga)."""
    if not CODICE.fullmatch(codice):
        raise ValueError("codice commessa non valido")
    nome = nome_sicuro(nome)
    ext = Path(nome).suffix.lower()
    if ext not in ESTENSIONI:
        raise ValueError(f"tipo di file non ammesso ({ext or 'senza estensione'})")
    if not dati:
        raise ValueError("file vuoto")
    if len(dati) > MAX_ALLEGATO:
        raise ValueError("file troppo grande (massimo 50 MB)")
    if not isinstance(riga, int) or not 0 <= riga < 14:
        raise ValueError("riga del verbale non valida")
    rel = f"{codice}/{uuid.uuid4().hex[:12]}{ext}"
    dest = DATI / "allegati" / rel
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest.write_bytes(dati)
    with _db(db) as c:
        cur = c.execute("INSERT INTO allegati(codice, nome, riga, file, dimensione, caricato_il, caricato_da) VALUES (?,?,?,?,?,?,?)",
                        (codice, nome, riga, rel, len(dati), _ora(), chi))
        _evento(c, chi, codice, "documento allegato", f"{nome} ({len(dati) // 1024} KB), riga {riga + 1} del verbale")
    return next(a for a in allegati_di(codice, db) if a["id"] == cur.lastrowid)


def allegato(allegato_id, db=None):
    """-> (dati dell'allegato, percorso del file) o None."""
    with _db(db) as c:
        r = c.execute("SELECT * FROM allegati WHERE id=?", (allegato_id,)).fetchone()
    return (dict(_vista(r), codice=r["codice"]), DATI / "allegati" / r["file"]) if r else None


def elimina_allegato(allegato_id, chi, db=None):
    with _db(db) as c:
        r = c.execute("SELECT * FROM allegati WHERE id=?", (allegato_id,)).fetchone()
        if not r:
            raise ValueError("documento sconosciuto")
        if r["copiato_il"]:
            raise ValueError("il documento è già in 01_Amm sul file server: va tolto da lì")
        c.execute("DELETE FROM allegati WHERE id=?", (allegato_id,))
        _evento(c, chi, r["codice"], "documento tolto", r["nome"])
    try:
        (DATI / "allegati" / r["file"]).unlink()
    except OSError:
        pass
    return r["codice"]


def allegato_copiato(allegato_id, percorso, chi="script", db=None):
    with _db(db) as c:
        r = c.execute("SELECT codice, nome, copiato_il FROM allegati WHERE id=?", (allegato_id,)).fetchone()
        if not r:
            raise ValueError("documento sconosciuto")
        if not r["copiato_il"]:
            c.execute("UPDATE allegati SET copiato_il=?, copiato_in=? WHERE id=?", (_ora(), str(percorso)[:300], allegato_id))
            _evento(c, chi, r["codice"], "documento copiato in 01_Amm", r["nome"])


def registro(codice=None, n=50, db=None):
    with _db(db) as c:
        q, a = ("SELECT * FROM eventi WHERE codice=? ORDER BY id DESC LIMIT ?", (codice, n)) if codice else ("SELECT * FROM eventi ORDER BY id DESC LIMIT ?", (n,))
        return [dict(r) for r in c.execute(q, a)]


def copia_sicurezza(tenere=30):
    """Una copia al giorno del database, le ultime `tenere`."""
    sorgente = DATI / "apertura.db"
    if not sorgente.exists():
        return None
    cartella = DATI / "copie"
    cartella.mkdir(mode=0o700, exist_ok=True)
    dest = cartella / f"apertura-{time.strftime('%Y%m%d')}.db"
    if not dest.exists():
        with sqlite3.connect(sorgente) as a, sqlite3.connect(dest) as b:
            a.backup(b)
    for vecchia in sorted(cartella.glob("apertura-*.db"))[:-tenere]:
        vecchia.unlink()
    return dest
