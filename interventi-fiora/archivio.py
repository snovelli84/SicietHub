"""Archivio di SICIET Interventi Fiora: ODL, righe del consuntivo, allegati e prezzario. SQLite sul Mac mini, con registro delle modifiche.
Il consuntivo si calcola come nel foglio Excel di oggi: netto unitario = prezzo × (1 − sconto 1) × (1 − sconto 2).
I materiali fuori prezzario sono righe con il costo di acquisto e due sconti NEGATIVI (le maggiorazioni +10% e +15%)."""
import os
import hashlib
import json
import re
import secrets
import shutil
import sqlite3
import time
import uuid
from pathlib import Path

import scadenze

QUI = Path(__file__).resolve().parent
DATI = Path(os.environ.get("SICIET_INTERVENTI_DATI") or QUI / "dati-locali")
DA_CONFERMARE = "Da confermare apertura"        # richiesta arrivata dal cliente (pagina esterna): l'ufficio la controlla e la conferma
STATI = (DA_CONFERMARE, "Da eseguire", "In corso", "Sospeso", "Completato")
COMMESSA = "S1941"
COMMESSE_INIZIALI = (("S1941", "Acquedotto del Fiora – Lotto 1 Grosseto", "Manutenzione Straordinaria e Nuove Installazioni Telecontrollo Acquedotto del Fiora – Lotto 1 Grosseto"),
                     ("S1856", "", ""), ("S2057", "", ""))     # nomi e titoli delle altre si completano nella tabella commesse
MAGGIORAZIONI = (-0.10, -0.15)                  # sconti negativi = ricarico sul costo dei materiali
ESTENSIONI = {".pdf", ".jpg", ".jpeg", ".png", ".heic", ".webp", ".gif", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".txt", ".zip", ".eml", ".msg", ".dwg"}
MAX_ALLEGATO = 30 * 1024 * 1024
CAMPI = ("odl", "oda", "ricevuto_il", "misto", "coordinate", "data_richiesta", "data_fine_esecuzione", "comune", "impianto", "intervento", "priorita", "commessa",
         "caposquadra", "secondo_tecnico", "stato", "data_prevista", "data_inizio", "data_termine", "note_tecniche",
         "data_invio_contabilita", "tipo_intervento", "ultimo_sap", "sal_n", "importo_sal", "importo_precedente")
APERTURA = ("odl", "oda", "ricevuto_il", "data_richiesta", "data_fine_esecuzione", "comune", "impianto", "intervento", "priorita")   # i dati dell'apertura intervento
DATE = {"data_richiesta", "data_fine_esecuzione", "data_prevista", "data_inizio", "data_termine", "data_invio_contabilita", "ultimo_sap"}
NUMERI = {"importo_sal", "importo_precedente"}
ESITI = ("Guasto risolto", "Necessita ulteriore intervento", "Rimane da rimontare la macchina")
STATO_DA_ESITO = {"Guasto risolto": "Completato", "Necessita ulteriore intervento": "In corso", "Rimane da rimontare la macchina": "Sospeso"}


def _db(percorso=None):
    p = Path(percorso) if percorso else DATI / "interventi.db"
    p.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript("""
        CREATE TABLE IF NOT EXISTS odl(
            id INTEGER PRIMARY KEY AUTOINCREMENT, pos TEXT NOT NULL DEFAULT '', odl TEXT NOT NULL, oda TEXT NOT NULL DEFAULT '',
            data_richiesta TEXT NOT NULL DEFAULT '', data_fine_esecuzione TEXT NOT NULL DEFAULT '', comune TEXT NOT NULL DEFAULT '',
            impianto TEXT NOT NULL DEFAULT '', intervento TEXT NOT NULL DEFAULT '', priorita TEXT NOT NULL DEFAULT 'Standard',
            commessa TEXT NOT NULL DEFAULT 'S1941', caposquadra TEXT NOT NULL DEFAULT '', secondo_tecnico TEXT NOT NULL DEFAULT '',
            stato TEXT NOT NULL DEFAULT 'Da eseguire', data_prevista TEXT NOT NULL DEFAULT '', data_inizio TEXT NOT NULL DEFAULT '',
            data_termine TEXT NOT NULL DEFAULT '', note_tecniche TEXT NOT NULL DEFAULT '', data_invio_contabilita TEXT NOT NULL DEFAULT '',
            tipo_intervento TEXT NOT NULL DEFAULT '', ultimo_sap TEXT NOT NULL DEFAULT '', sal_n TEXT NOT NULL DEFAULT '',
            importo_sal REAL, importo_precedente REAL, n_consuntivo INTEGER, data_consuntivo TEXT NOT NULL DEFAULT '',
            creato_il TEXT NOT NULL, aggiornato_il TEXT NOT NULL, aggiornato_da TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS righe(
            id INTEGER PRIMARY KEY AUTOINCREMENT, odl_id INTEGER NOT NULL REFERENCES odl(id) ON DELETE CASCADE, ord INTEGER NOT NULL DEFAULT 0,
            data TEXT NOT NULL DEFAULT '', codice TEXT NOT NULL DEFAULT '', descrizione TEXT NOT NULL DEFAULT '', um TEXT NOT NULL DEFAULT '',
            quantita REAL NOT NULL DEFAULT 0, prezzo REAL NOT NULL DEFAULT 0, sconto1 REAL NOT NULL DEFAULT 0, sconto2 REAL NOT NULL DEFAULT 0,
            materiale INTEGER NOT NULL DEFAULT 0, nota TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS allegati(
            id INTEGER PRIMARY KEY AUTOINCREMENT, odl_id INTEGER NOT NULL REFERENCES odl(id) ON DELETE CASCADE, nome TEXT NOT NULL, file TEXT NOT NULL,
            tipo TEXT NOT NULL DEFAULT '', dimensione INTEGER NOT NULL DEFAULT 0, categoria TEXT NOT NULL DEFAULT '',
            caricato_il TEXT NOT NULL, caricato_da TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS commesse(codice TEXT PRIMARY KEY, nome TEXT NOT NULL DEFAULT '', titolo TEXT NOT NULL DEFAULT '', ordine INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS prezzario(
            commessa TEXT NOT NULL DEFAULT 'S1941', codice TEXT NOT NULL, descrizione TEXT NOT NULL, um TEXT NOT NULL DEFAULT '', prezzo REAL NOT NULL DEFAULT 0,
            sconto1 REAL NOT NULL DEFAULT 0, sconto2 REAL NOT NULL DEFAULT 0, preferito INTEGER NOT NULL DEFAULT 0, nota TEXT NOT NULL DEFAULT '',
            versione TEXT NOT NULL DEFAULT '', PRIMARY KEY(commessa, codice));
        CREATE TABLE IF NOT EXISTS rapporti(
            id INTEGER PRIMARY KEY AUTOINCREMENT, odl_id INTEGER NOT NULL REFERENCES odl(id) ON DELETE CASCADE, data TEXT NOT NULL DEFAULT '',
            stato TEXT NOT NULL DEFAULT '', caposquadra TEXT NOT NULL DEFAULT '', secondo_tecnico TEXT NOT NULL DEFAULT '', ore REAL,
            attivita TEXT NOT NULL DEFAULT '', materiali TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
            creato_il TEXT NOT NULL, creato_da TEXT NOT NULL DEFAULT '', login TEXT NOT NULL DEFAULT '', letto INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS utenti_app(login TEXT PRIMARY KEY, nome TEXT NOT NULL DEFAULT '', ruolo TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS utenti_adf(login TEXT PRIMARY KEY, nome TEXT NOT NULL DEFAULT '', sale TEXT NOT NULL, hash TEXT NOT NULL,
            commesse TEXT NOT NULL DEFAULT '[]', attivo INTEGER NOT NULL DEFAULT 1, versione INTEGER NOT NULL DEFAULT 1, creato_il TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS rapporti_adf(uid TEXT PRIMARY KEY, rapporto_id INTEGER, importato_il TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS foto_adf(fid TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS richieste_cliente(uid TEXT PRIMARY KEY, odl_id INTEGER, esito TEXT NOT NULL DEFAULT '', importato_il TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS eventi(id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT NOT NULL, chi TEXT NOT NULL, odl_id INTEGER, azione TEXT NOT NULL, dettaglio TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS righe_odl ON righe(odl_id, ord);
        CREATE INDEX IF NOT EXISTS allegati_odl ON allegati(odl_id);
    """)
    _migra(c)
    return c


def _migra(c):
    """Archivi nati prima: prezzario unico (S1941); ODL unico (ma lo stesso ODL può avere più ODA, e quindi più interventi)."""
    sql = c.execute("SELECT sql FROM sqlite_master WHERE name='odl'").fetchone()[0]
    if "odl TEXT NOT NULL UNIQUE" in sql:
        c.commit()
        c.execute("PRAGMA foreign_keys=OFF")
        c.executescript("ALTER TABLE odl RENAME TO odl_old; " + sql.replace("odl TEXT NOT NULL UNIQUE", "odl TEXT NOT NULL").replace("CREATE TABLE odl(", "CREATE TABLE odl(", 1)
                        + "; INSERT INTO odl SELECT * FROM odl_old; DROP TABLE odl_old;")
        c.execute("PRAGMA foreign_keys=ON")
    if "ricevuto_il" not in [r[1] for r in c.execute("PRAGMA table_info(odl)")]:
        c.execute("ALTER TABLE odl ADD COLUMN ricevuto_il TEXT NOT NULL DEFAULT ''")      # data e ora di arrivo della richiesta: da qui conta la scadenza
    for tab, cols in (("rapporti", (("mezzo", "TEXT NOT NULL DEFAULT ''"), ("ora_inizio", "TEXT NOT NULL DEFAULT ''"), ("ora_fine", "TEXT NOT NULL DEFAULT ''"),
                                    ("n_operatori", "INTEGER"), ("esito", "TEXT NOT NULL DEFAULT ''"), ("misto", "INTEGER NOT NULL DEFAULT 0"),
                                    ("firmatario", "TEXT NOT NULL DEFAULT ''"), ("firma", "TEXT NOT NULL DEFAULT ''"), ("lat", "REAL"), ("lon", "REAL"))),
                      ("odl", (("misto", "INTEGER NOT NULL DEFAULT 0"), ("coordinate", "TEXT NOT NULL DEFAULT ''")))):
        esistenti = [r[1] for r in c.execute(f"PRAGMA table_info({tab})")]
        for nome, tipo in cols:
            if nome not in esistenti:
                c.execute(f"ALTER TABLE {tab} ADD COLUMN {nome} {tipo}")
    c.execute("CREATE TABLE IF NOT EXISTS avvisi_scadenza(odl_id INTEGER NOT NULL, livello TEXT NOT NULL, quando TEXT NOT NULL, PRIMARY KEY(odl_id, livello))")
    if "rapporto_id" not in [r[1] for r in c.execute("PRAGMA table_info(allegati)")]:
        c.execute("ALTER TABLE allegati ADD COLUMN rapporto_id INTEGER")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS odl_unico ON odl(commessa, odl, oda)")
    if "commessa" not in [r[1] for r in c.execute("PRAGMA table_info(prezzario)")]:
        c.executescript("""ALTER TABLE prezzario RENAME TO prezzario_old;
            CREATE TABLE prezzario(commessa TEXT NOT NULL DEFAULT 'S1941', codice TEXT NOT NULL, descrizione TEXT NOT NULL, um TEXT NOT NULL DEFAULT '',
                prezzo REAL NOT NULL DEFAULT 0, sconto1 REAL NOT NULL DEFAULT 0, sconto2 REAL NOT NULL DEFAULT 0, preferito INTEGER NOT NULL DEFAULT 0,
                nota TEXT NOT NULL DEFAULT '', versione TEXT NOT NULL DEFAULT '', PRIMARY KEY(commessa, codice));
            INSERT INTO prezzario(codice, descrizione, um, prezzo, sconto1, sconto2, preferito, nota, versione)
                SELECT codice, descrizione, um, prezzo, sconto1, sconto2, preferito, nota, versione FROM prezzario_old;
            DROP TABLE prezzario_old;""")
    for i, (cod, nome, titolo) in enumerate(COMMESSE_INIZIALI):
        c.execute("INSERT OR IGNORE INTO commesse(codice, nome, titolo, ordine) VALUES (?,?,?,?)", (cod, nome, titolo, i))
    c.commit()


def _ora():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _evento(c, chi, odl_id, azione, dettaglio=""):
    c.execute("INSERT INTO eventi(quando, chi, odl_id, azione, dettaglio) VALUES (?,?,?,?,?)", (_ora(), chi, odl_id, azione, dettaglio[:500]))


# ---------- calcolo ----------
def netto_unitario(r):
    return r["prezzo"] * (1 - r["sconto1"]) * (1 - r["sconto2"])


def importi_riga(r):
    """(importo lordo, importo netto). Per i materiali il «lordo» è già il costo con le maggiorazioni."""
    netto = netto_unitario(r) * r["quantita"]
    return (netto if r.get("materiale") else r["prezzo"] * r["quantita"]), netto


def totali(righe):
    lordo = netto = 0.0
    for r in righe:
        a, b = importi_riga(r)
        lordo += a
        netto += b
    return lordo, netto


def _arricchisci(o, righe, allegati=None):
    d = dict(o)
    lordo, netto = totali(righe)
    d["totale_lordo"], d["totale_netto"] = lordo, netto
    importo = netto if righe else d.get("importo_precedente")
    d["importo"] = importo
    d["delta"] = (d["importo_sal"] - importo) if (d.get("importo_sal") is not None and importo is not None) else None
    d["emesso"] = d.get("n_consuntivo") is not None
    d["n_righe"] = len(righe)
    d["scad"] = scadenze.calcola(d)
    if allegati is not None:
        d["allegati"] = allegati
    return d


def _righe_di(c, odl_id):
    return [dict(r) for r in c.execute("SELECT * FROM righe WHERE odl_id=? ORDER BY ord, id", (odl_id,))]


def commesse(db=None):
    with _db(db) as c:
        return [dict(r, n_odl=c.execute("SELECT count(*) FROM odl WHERE commessa=?", (r["codice"],)).fetchone()[0],
                     n_voci=c.execute("SELECT count(*) FROM prezzario WHERE commessa=?", (r["codice"],)).fetchone()[0])
                for r in c.execute("SELECT * FROM commesse ORDER BY ordine, codice")]


def elenco(db=None, commessa=None):
    with _db(db) as c:
        righe = {}
        for r in c.execute("SELECT * FROM righe ORDER BY odl_id, ord, id"):
            righe.setdefault(r["odl_id"], []).append(dict(r))
        n_all = {r[0]: r[1] for r in c.execute("SELECT odl_id, count(*) FROM allegati GROUP BY odl_id")}
        out = [dict(_arricchisci(o, righe.get(o["id"], [])), n_allegati=n_all.get(o["id"], 0)) for o in c.execute("SELECT * FROM odl WHERE (? IS NULL OR commessa=?) ORDER BY pos, id", (commessa, commessa))]
    return out


def leggi(odl_id, db=None):
    with _db(db) as c:
        o = c.execute("SELECT * FROM odl WHERE id=?", (odl_id,)).fetchone()
        if not o:
            return None
        righe = _righe_di(c, odl_id)
        allegati = [dict(a) for a in c.execute("SELECT id, nome, tipo, dimensione, categoria, caricato_il, caricato_da FROM allegati WHERE odl_id=? ORDER BY id", (odl_id,))]
    d = _arricchisci(o, righe, allegati)
    d["righe"] = righe
    for r in righe:
        r["netto_unitario"] = netto_unitario(r)
        r["importo_lordo"], r["importo_netto"] = importi_riga(r)
    return d


# ---------- scrittura ----------
def _pulisci(campo, v):
    if campo in NUMERI:
        if v in (None, ""):
            return None
        return float(str(v).replace(",", "."))
    if campo == "ricevuto_il":
        return scadenze.normalizza(v)
    if campo == "misto":
        return 1 if str(v).lower() in ("1", "true", "on", "si", "sì") else 0
    if campo == "coordinate":
        v = " ".join(str(v or "").replace(";", ",").split())
        if v and not re.fullmatch(r"-?\d{1,2}(\.\d+)?\s*,\s*-?\d{1,3}(\.\d+)?", v):
            raise ValueError("coordinate non valide: scrivi latitudine e longitudine, per esempio 42.43967, 11.21765")
        return v.replace(" ", "")
    v = " ".join(str(v or "").split()) if campo not in ("note_tecniche",) else str(v or "").strip()
    if campo in DATE and v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ValueError(f"data non valida per «{campo}»: usa AAAA-MM-GG")
    if campo == "stato" and v not in STATI:
        raise ValueError("stato non valido")
    if campo == "odl" and not re.fullmatch(r"\d{6,12}", v):
        raise ValueError("il numero ODL deve avere da 6 a 12 cifre")
    return v[:2000]


def crea(dati, chi, db=None):
    with _db(db) as c:
        v = {k: _pulisci(k, dati.get(k, "")) for k in CAMPI if k in dati}
        if not v.get("odl"):
            raise ValueError("manca il numero ODL")
        v.setdefault("priorita", "Standard")
        if v["priorita"] in scadenze.PRIORITA and not v.get("ricevuto_il"):
            v["ricevuto_il"] = time.strftime(scadenze.FORMATO)        # il conto alla rovescia parte da quando lo inseriamo, se non si indica altro
        v.setdefault("commessa", COMMESSA)
        if c.execute("SELECT 1 FROM odl WHERE commessa=? AND odl=? AND oda=?", (v["commessa"], v["odl"], v.get("oda", ""))).fetchone():
            raise ValueError("questo ODL (con questo ODA) esiste già")
        if not c.execute("SELECT 1 FROM commesse WHERE codice=?", (v["commessa"],)).fetchone():
            raise ValueError("commessa sconosciuta")
        v.setdefault("stato", "Da eseguire")
        pos = "%04d" % (1 + max([int(p[0]) for p in c.execute("SELECT pos FROM odl WHERE commessa=?", (v["commessa"],)) if str(p[0]).isdigit()] or [0]))
        v["pos"] = pos
        v["creato_il"] = v["aggiornato_il"] = _ora()
        v["aggiornato_da"] = chi
        cur = c.execute(f"INSERT INTO odl({','.join(v)}) VALUES ({','.join('?' * len(v))})", list(v.values()))
        _evento(c, chi, cur.lastrowid, "intervento aperto", f"ODL {v['odl']}")
        nuovo = cur.lastrowid
    return leggi(nuovo, db)


def richiesta_cliente(uid, commessa, r, ricevuto, db=None):
    """Una richiesta arrivata dalla pagina esterna del cliente (es. Teatek per S2057): diventa un ODL «Da confermare apertura».
    -> (esito, odl): «creato», «duplicato» (stesso ODL e ODA già presenti: non si crea niente) o «già importata»."""
    with _db(db) as c:
        gia = c.execute("SELECT odl_id, esito FROM richieste_cliente WHERE uid=?", (uid,)).fetchone()
    if gia:
        return "già importata", (leggi(gia[0], db) if gia[0] else None)
    ricevuto_il = time.strftime(scadenze.FORMATO, time.localtime(int(ricevuto))) if ricevuto else time.strftime(scadenze.FORMATO)
    fem = str(r.get("fem") or "")
    note = f"Richiesta inviata dal cliente dalla pagina esterna il {ricevuto_il}."
    dati = dict(odl=r.get("odl", ""), oda=r.get("oda", ""), data_richiesta=r.get("data", ""), priorita=fem if fem in scadenze.PRIORITA else "Standard",
                comune=r.get("comune", ""), impianto=r.get("impianto", ""), coordinate=r.get("coordinate", ""), intervento=r.get("descrizione", ""),
                commessa=commessa, stato=DA_CONFERMARE, ricevuto_il=ricevuto_il, note_tecniche=note)
    chi = "Richiesta cliente (pagina esterna)"
    try:
        _pulisci("coordinate", dati["coordinate"])
    except ValueError:                       # scritte in un altro formato (gradi, primi…): non si perdono, restano nelle note
        dati["note_tecniche"] += f" Coordinate indicate dal cliente (formato non riconosciuto): {dati['coordinate']}"
        dati["coordinate"] = ""
    try:
        o = crea(dati, chi, db)
        esito = "creato"
    except ValueError as e:
        if "esiste già" not in str(e):
            raise
        with _db(db) as c:
            x = c.execute("SELECT id FROM odl WHERE commessa=? AND odl=? AND oda=?", (commessa, dati["odl"], dati["oda"])).fetchone()
            _evento(c, chi, x[0] if x else None, "richiesta duplicata", f"ODL {dati['odl']} / ODA {dati['oda']}: la richiesta del cliente non ha creato un nuovo intervento")
        o, esito = (leggi(x[0], db) if x else None), "duplicato"
    with _db(db) as c:
        c.execute("INSERT INTO richieste_cliente(uid, odl_id, esito, importato_il) VALUES (?,?,?,?)", (uid, o["id"] if o else None, esito, _ora()))
    return esito, o


def conferma_apertura(odl_id, chi, db=None):
    """L'ufficio ha controllato la richiesta del cliente: l'intervento diventa «Da eseguire» e si vede ai tecnici."""
    with _db(db) as c:
        o = c.execute("SELECT stato FROM odl WHERE id=?", (odl_id,)).fetchone()
        if not o:
            raise ValueError("intervento sconosciuto")
        if o[0] != DA_CONFERMARE:
            raise ValueError("l'apertura è già stata confermata")
        c.execute("UPDATE odl SET stato='Da eseguire', aggiornato_il=?, aggiornato_da=? WHERE id=?", (_ora(), chi, odl_id))
        _evento(c, chi, odl_id, "apertura confermata")
    return leggi(odl_id, db)


def modifica(odl_id, dati, chi, db=None):
    with _db(db) as c:
        o = c.execute("SELECT * FROM odl WHERE id=?", (odl_id,)).fetchone()
        if not o:
            raise ValueError("intervento sconosciuto")
        v = {k: _pulisci(k, dati[k]) for k in CAMPI if k in dati}
        if ("odl" in v or "oda" in v) and c.execute("SELECT 1 FROM odl WHERE commessa=? AND odl=? AND oda=? AND id<>?",
                                                    (o["commessa"], v.get("odl", o["odl"]), v.get("oda", o["oda"]), odl_id)).fetchone():
            raise ValueError("questo ODL (con questo ODA) esiste già")
        cambi = {k: x for k, x in v.items() if x != o[k]}
        if cambi:
            c.execute(f"UPDATE odl SET {','.join(k + '=?' for k in cambi)}, aggiornato_il=?, aggiornato_da=? WHERE id=?",
                      [*cambi.values(), _ora(), chi, odl_id])
            _evento(c, chi, odl_id, "dati modificati", ", ".join(f"{k}: {str(o[k])[:30]} → {str(x)[:30]}" for k, x in cambi.items()))
    return leggi(odl_id, db)


def _num(x, nome):
    try:
        return float(str(x).replace(",", ".")) if x not in (None, "") else 0.0
    except ValueError:
        raise ValueError(f"numero non valido in «{nome}»")


def salva_righe(odl_id, righe, chi, db=None):
    """Sostituisce tutte le righe del consuntivo. Il prezzo di una riga a prezzario si legge SEMPRE dal prezzario, non dal browser."""
    pulite = []
    with _db(db) as c:
        o = c.execute("SELECT commessa FROM odl WHERE id=?", (odl_id,)).fetchone()
        if not o:
            raise ValueError("intervento sconosciuto")
        for i, r in enumerate(righe[:200]):
            codice = str(r.get("codice", "")).strip()
            materiale = bool(r.get("materiale"))
            q = _num(r.get("quantita"), "quantità")
            if q < 0 or q > 1e6:
                raise ValueError("quantità non valida")
            data = str(r.get("data", "")).strip()
            if data and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data):
                raise ValueError("data non valida in una riga")
            if materiale:
                prezzo = _num(r.get("prezzo"), "costo")
                if prezzo < 0:
                    raise ValueError("il costo non può essere negativo")
                desc, um, s1, s2 = str(r.get("descrizione", "")).strip()[:600], str(r.get("um", "cad.")).strip()[:12], *MAGGIORAZIONI
                if not desc:
                    raise ValueError("manca la descrizione di un materiale")
            else:
                p = c.execute("SELECT * FROM prezzario WHERE commessa=? AND codice=?", (o["commessa"], codice)).fetchone()
                if not p:
                    raise ValueError(f"codice non presente nel prezzario: {codice}")
                prezzo, desc, um, s1, s2 = p["prezzo"], p["descrizione"], p["um"], p["sconto1"], p["sconto2"]
            pulite.append(dict(ord=i, data=data, codice="" if materiale else codice, descrizione=desc, um=um, quantita=q, prezzo=prezzo,
                               sconto1=s1, sconto2=s2, materiale=int(materiale), nota=str(r.get("nota", "")).strip()[:600]))
        vecchio = totali(_righe_di(c, odl_id))[1]
        c.execute("DELETE FROM righe WHERE odl_id=?", (odl_id,))
        for r in pulite:
            c.execute("INSERT INTO righe(odl_id, ord, data, codice, descrizione, um, quantita, prezzo, sconto1, sconto2, materiale, nota) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      (odl_id, r["ord"], r["data"], r["codice"], r["descrizione"], r["um"], r["quantita"], r["prezzo"], r["sconto1"], r["sconto2"], r["materiale"], r["nota"]))
        nuovo = totali(pulite)[1]
        c.execute("UPDATE odl SET aggiornato_il=?, aggiornato_da=? WHERE id=?", (_ora(), chi, odl_id))
        _evento(c, chi, odl_id, "consuntivo modificato", f"{len(pulite)} righe, netto {nuovo:.2f} € (prima {vecchio:.2f} €)")
    return leggi(odl_id, db)


def emetti(odl_id, chi, db=None):
    """Assegna il numero di consuntivo (progressivo per commessa, senza buchi). Se è già emesso non cambia nulla."""
    with _db(db) as c:
        o = c.execute("SELECT * FROM odl WHERE id=?", (odl_id,)).fetchone()
        if not o:
            raise ValueError("intervento sconosciuto")
        if o["n_consuntivo"] is not None:
            return leggi(odl_id, db)
        if not _righe_di(c, odl_id):
            raise ValueError("il consuntivo non ha righe")
        n = (c.execute("SELECT max(n_consuntivo) FROM odl WHERE commessa=?", (o["commessa"],)).fetchone()[0] or 0) + 1
        c.execute("UPDATE odl SET n_consuntivo=?, data_consuntivo=?, aggiornato_il=?, aggiornato_da=? WHERE id=?", (n, time.strftime("%Y-%m-%d"), _ora(), chi, odl_id))
        _evento(c, chi, odl_id, "consuntivo emesso", f"n. {n}")
    return leggi(odl_id, db)


def elimina(odl_id, chi, db=None):
    with _db(db) as c:
        o = c.execute("SELECT * FROM odl WHERE id=?", (odl_id,)).fetchone()
        if not o:
            raise ValueError("intervento sconosciuto")
        if o["n_consuntivo"] is not None:
            raise ValueError("il consuntivo è già stato emesso: l'intervento non si cancella")
        files = [r[0] for r in c.execute("SELECT file FROM allegati WHERE odl_id=?", (odl_id,))]
        c.execute("DELETE FROM odl WHERE id=?", (odl_id,))
        _evento(c, chi, odl_id, "intervento cancellato", f"ODL {o['odl']}")
    for f in files:
        try:
            (DATI / "allegati" / f).unlink()
        except OSError:
            pass


# ---------- allegati ----------
def nome_sicuro(nome):
    base = os.path.basename(str(nome).replace("\\", "/"))
    base = re.sub(r"[^\w .()\-]", "_", base, flags=re.U).strip(" .") or "allegato"
    return base[:120]


def aggiungi_allegato(odl_id, nome, dati, chi, categoria="", db=None, rapporto_id=None):
    nome = nome_sicuro(nome)
    ext = Path(nome).suffix.lower()
    if ext not in ESTENSIONI:
        raise ValueError(f"tipo di file non ammesso ({ext or 'senza estensione'})")
    if not dati:
        raise ValueError("file vuoto")
    if len(dati) > MAX_ALLEGATO:
        raise ValueError("file troppo grande (massimo 30 MB)")
    with _db(db) as c:
        if not c.execute("SELECT 1 FROM odl WHERE id=?", (odl_id,)).fetchone():
            raise ValueError("intervento sconosciuto")
        rel = f"{odl_id}/{uuid.uuid4().hex[:10]}{ext}"
        dest = DATI / "allegati" / rel
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest.write_bytes(dati)
        cur = c.execute("INSERT INTO allegati(odl_id, nome, file, tipo, dimensione, categoria, caricato_il, caricato_da, rapporto_id) VALUES (?,?,?,?,?,?,?,?,?)",
                        (odl_id, nome, rel, ext, len(dati), categoria[:40], _ora(), chi, rapporto_id))
        _evento(c, chi, odl_id, "allegato aggiunto", nome)
        return cur.lastrowid


def allegato(allegato_id, db=None):
    with _db(db) as c:
        a = c.execute("SELECT * FROM allegati WHERE id=?", (allegato_id,)).fetchone()
    if not a:
        return None
    return dict(a), (DATI / "allegati" / a["file"])


def elimina_allegato(allegato_id, chi, db=None):
    with _db(db) as c:
        a = c.execute("SELECT * FROM allegati WHERE id=?", (allegato_id,)).fetchone()
        if not a:
            raise ValueError("allegato sconosciuto")
        c.execute("DELETE FROM allegati WHERE id=?", (allegato_id,))
        _evento(c, chi, a["odl_id"], "allegato tolto", a["nome"])
    try:
        (DATI / "allegati" / a["file"]).unlink()
    except OSError:
        pass


# ---------- dal campo ----------
FOTO_CAMPO = {".jpg", ".jpeg", ".png", ".heic", ".webp", ".pdf"}


def ruolo_app(login, db=None):
    """'campo' = vede solo la pagina dei tecnici; 'ufficio' (o chi non è in elenco) = tutto. Gli amministratori li decide l'HUB."""
    with _db(db) as c:
        r = c.execute("SELECT ruolo FROM utenti_app WHERE login=?", (str(login).lower(),)).fetchone()
    return r[0] if r else "ufficio"


def utenti(db=None):
    with _db(db) as c:
        return [dict(r) for r in c.execute("SELECT * FROM utenti_app ORDER BY ruolo, nome, login")]


def imposta_utente(login, nome, ruolo, chi, db=None):
    login = re.sub(r"[^\w.\-]", "", str(login).lower())[:60]
    if not login:
        raise ValueError("manca il nome utente")
    with _db(db) as c:
        if ruolo in ("", None, "rimuovi"):
            c.execute("DELETE FROM utenti_app WHERE login=?", (login,))
            _evento(c, chi, None, "utente tolto", login)
        elif ruolo in ("campo", "ufficio"):
            c.execute("INSERT OR REPLACE INTO utenti_app(login, nome, ruolo) VALUES (?,?,?)", (login, str(nome)[:80], ruolo))
            _evento(c, chi, None, "utente impostato", f"{login}: {ruolo}")
        else:
            raise ValueError("ruolo non valido")
    return utenti(db)


def elenco_campo(commessa, db=None):
    """Quello che vede un tecnico: gli interventi ancora aperti, senza importi."""
    cols = ("id", "pos", "odl", "oda", "comune", "impianto", "intervento", "priorita", "stato", "caposquadra", "secondo_tecnico", "data_fine_esecuzione", "n_consuntivo", "coordinate", "misto", "ricevuto_il")
    with _db(db) as c:
        out = []
        for o in c.execute("SELECT * FROM odl WHERE commessa=? AND stato<>'Da confermare apertura' AND (stato<>'Completato' OR n_consuntivo IS NULL) ORDER BY "
                           "CASE priorita WHEN 'Emergenza' THEN 0 WHEN 'Urgente' THEN 1 ELSE 2 END, pos", (commessa,)):
            d = {k: o[k] for k in cols}
            d["n_rapporti"] = c.execute("SELECT count(*) FROM rapporti WHERE odl_id=?", (o["id"],)).fetchone()[0]
            out.append(d)
    return out


def rapporti_di(odl_id, db=None):
    with _db(db) as c:
        out = []
        for r in c.execute("SELECT * FROM rapporti WHERE odl_id=? ORDER BY id DESC", (odl_id,)):
            d = dict(r)
            d["ha_firma"] = bool(d.pop("firma", ""))
            d["foto"] = [dict(a) for a in c.execute("SELECT id, nome, tipo, dimensione FROM allegati WHERE rapporto_id=? ORDER BY id", (r["id"],))]
            out.append(d)
    return out


def nuovo_rapporto(odl_id, dati, chi, login="", db=None):
    """Il resoconto che il tecnico manda a fine intervento. Aggiorna stato e date dell'ODL solo dove sono ancora vuote o se cambia lo stato."""
    data = str(dati.get("data") or time.strftime("%Y-%m-%d")).strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data):
        raise ValueError("data non valida")
    esito = str(dati.get("esito") or "").strip()
    if esito and esito not in ESITI:
        raise ValueError("esito non valido")
    stato = str(dati.get("stato") or "") or STATO_DA_ESITO.get(esito, "")
    if stato and stato not in STATI:
        raise ValueError("stato non valido")
    ora_i, ora_f = (str(dati.get(k) or "").strip() for k in ("ora_inizio", "ora_fine"))
    for h in (ora_i, ora_f):
        if h and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", h):
            raise ValueError("orario non valido (HH:MM)")
    firma = str(dati.get("firma") or "")
    if firma and (not firma.startswith("data:image/png;base64,") or len(firma) > 150_000):
        raise ValueError("firma non valida")
    try:
        lat = float(dati["lat"]) if dati.get("lat") not in (None, "") else None
        lon = float(dati["lon"]) if dati.get("lon") not in (None, "") else None
    except (TypeError, ValueError):
        lat = lon = None
    if lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180):
        lat = lon = None
    try:
        n_op = int(dati["n_operatori"]) if dati.get("n_operatori") not in (None, "") else None
    except (TypeError, ValueError):
        n_op = None
    attivita = str(dati.get("attivita") or "").strip()[:4000]
    if not attivita:
        raise ValueError("scrivi le attività svolte")
    ore = dati.get("ore")
    ore = _num(ore, "ore") if ore not in (None, "") else None
    if ore is None and ora_i and ora_f:                      # le ore si ricavano da inizio e fine (anche a cavallo della mezzanotte)
        m = (int(ora_f[:2]) * 60 + int(ora_f[3:])) - (int(ora_i[:2]) * 60 + int(ora_i[3:]))
        ore = round((m % 1440) / 60, 2)
    if ore is not None and not 0 <= ore <= 500:
        raise ValueError("ore non valide")
    with _db(db) as c:
        o = c.execute("SELECT * FROM odl WHERE id=?", (odl_id,)).fetchone()
        if not o:
            raise ValueError("intervento sconosciuto")
        if o["n_consuntivo"] is not None and o["stato"] == "Completato":
            raise ValueError("questo intervento è già chiuso: avvisa l'ufficio")
        cap = " ".join(str(dati.get("caposquadra") or "").split())[:60]
        sec = " ".join(str(dati.get("secondo_tecnico") or "").split())[:60]
        misto = 1 if str(dati.get("misto") or "").lower() in ("1", "true", "on") else 0
        cur = c.execute("INSERT INTO rapporti(odl_id, data, stato, caposquadra, secondo_tecnico, ore, attivita, materiali, note, creato_il, creato_da, login,"
                        " mezzo, ora_inizio, ora_fine, n_operatori, esito, misto, firmatario, firma, lat, lon) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (odl_id, data, stato, cap, sec, ore, attivita, str(dati.get("materiali") or "").strip()[:2000], str(dati.get("note") or "").strip()[:2000], _ora(), chi, login,
                         " ".join(str(dati.get("mezzo") or "").split())[:60], ora_i, ora_f, n_op, esito, misto,
                         " ".join(str(dati.get("firmatario") or "").split())[:80], firma, lat, lon))
        agg = {}
        if misto and not o["misto"]:
            agg["misto"] = 1
        if lat is not None and not o["coordinate"]:
            agg["coordinate"] = f"{lat:.5f},{lon:.5f}"
        if stato and stato != o["stato"]:
            agg["stato"] = stato
        if cap and not o["caposquadra"]:
            agg["caposquadra"] = cap
        if sec and not o["secondo_tecnico"]:
            agg["secondo_tecnico"] = sec
        if not o["data_inizio"]:
            agg["data_inizio"] = data
        if stato == "Completato":
            agg["data_termine"] = data
        if agg:
            c.execute(f"UPDATE odl SET {','.join(k + '=?' for k in agg)}, aggiornato_il=?, aggiornato_da=? WHERE id=?", [*agg.values(), _ora(), chi, odl_id])
        _evento(c, chi, odl_id, "rapporto dal campo", f"{data} {stato}".strip())
        return cur.lastrowid


def foto_rapporto(rapporto_id, nome, dati, chi, db=None):
    if Path(nome_sicuro(nome)).suffix.lower() not in FOTO_CAMPO:
        raise ValueError("dal campo si caricano foto (jpg, png, heic) o pdf")
    with _db(db) as c:
        r = c.execute("SELECT odl_id FROM rapporti WHERE id=?", (rapporto_id,)).fetchone()
    if not r:
        raise ValueError("rapporto sconosciuto")
    return aggiungi_allegato(r[0], nome, dati, chi, "Dal campo", db, rapporto_id)


def rapporti_nuovi(commessa=None, db=None):
    with _db(db) as c:
        return {r[0]: r[1] for r in c.execute("SELECT odl_id, count(*) FROM rapporti r JOIN odl o ON o.id=r.odl_id WHERE letto=0 AND (? IS NULL OR o.commessa=?) GROUP BY odl_id", (commessa, commessa))}


def segna_letti(odl_id, db=None):
    with _db(db) as c:
        c.execute("UPDATE rapporti SET letto=1 WHERE odl_id=?", (odl_id,))


# ---------- tecnici sul campo (pagina esterna hub.siciet.it/adf) ----------
GIRI_ADF = 100000                                # gli stessi del servizio su Cloudflare


def impronta_adf(password, sale_hex):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(sale_hex), GIRI_ADF).hex()


def _password_nuova():
    return "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(10))


def _lista_commesse(c, commesse):
    valide = {r[0] for r in c.execute("SELECT codice FROM commesse")}
    out = [x for x in dict.fromkeys(str(x).strip().upper() for x in (commesse or [])) if x]
    if any(x not in valide for x in out):
        raise ValueError("commessa sconosciuta")
    return out


def utenti_adf(db=None):
    with _db(db) as c:
        return [dict(r, commesse=json.loads(r["commesse"]), attivo=bool(r["attivo"])) for r in
                c.execute("SELECT login, nome, commesse, attivo, creato_il FROM utenti_adf ORDER BY nome, login")]


def crea_utente_adf(login, nome, commesse, chi, db=None):
    """-> (utente, password): la password si vede UNA volta sola, qui non resta in chiaro."""
    login = re.sub(r"[^\w.\-]", "", str(login).lower())[:60]
    if len(login) < 2:
        raise ValueError("nome utente troppo corto")
    nome = " ".join(str(nome).split())[:80]
    if not nome:
        raise ValueError("scrivi nome e cognome")
    pw, sale = _password_nuova(), secrets.token_hex(16)
    with _db(db) as c:
        if c.execute("SELECT 1 FROM utenti_adf WHERE login=?", (login,)).fetchone():
            raise ValueError("questo utente c'è già")
        cm = _lista_commesse(c, commesse)
        c.execute("INSERT INTO utenti_adf(login, nome, sale, hash, commesse, creato_il) VALUES (?,?,?,?,?,?)",
                  (login, nome, sale, impronta_adf(pw, sale), json.dumps(cm), _ora()))
        _evento(c, chi, None, "tecnico creato", f"{login}: {', '.join(cm)}")
    return next(u for u in utenti_adf(db) if u["login"] == login), pw


def modifica_utente_adf(login, chi, nome=None, commesse=None, attivo=None, nuova_password=False, db=None):
    """Disattivare o cambiare la password toglie subito l'accesso ai telefoni già entrati (sale la «versione»)."""
    with _db(db) as c:
        u = c.execute("SELECT * FROM utenti_adf WHERE login=?", (login,)).fetchone()
        if not u:
            raise ValueError("utente sconosciuto")
        pw = None
        v = dict(nome=u["nome"] if nome is None else " ".join(str(nome).split())[:80],
                 commesse=u["commesse"] if commesse is None else json.dumps(_lista_commesse(c, commesse)),
                 attivo=u["attivo"] if attivo is None else int(bool(attivo)), sale=u["sale"], hash=u["hash"], versione=u["versione"])
        if nuova_password:
            pw, v["sale"] = _password_nuova(), secrets.token_hex(16)
            v["hash"] = impronta_adf(pw, v["sale"])
        if nuova_password or (attivo is not None and bool(attivo) != bool(u["attivo"])):
            v["versione"] += 1
        c.execute("UPDATE utenti_adf SET nome=?, commesse=?, attivo=?, sale=?, hash=?, versione=? WHERE login=?",
                  (v["nome"], v["commesse"], v["attivo"], v["sale"], v["hash"], v["versione"], login))
        _evento(c, chi, None, "tecnico modificato", f"{login}" + (" password nuova" if pw else "") + ("" if attivo is None else (" attivato" if attivo else " disattivato")))
    return pw


def utenti_per_cloud(db=None):
    with _db(db) as c:
        return [dict(login=r["login"], nome=r["nome"], sale=r["sale"], hash=r["hash"], commesse=json.loads(r["commesse"]), attivo=bool(r["attivo"]), versione=r["versione"])
                for r in c.execute("SELECT * FROM utenti_adf")]


# ---------- impostazioni ----------
def salva_commessa(codice, nome, titolo, chi, db=None, nuova=False):
    codice = str(codice).strip().upper()
    if not re.fullmatch(r"S\d{4}[A-Z]{0,4}\d{0,3}", codice):
        raise ValueError("codice commessa non valido (es. S2057)")
    with _db(db) as c:
        esiste = c.execute("SELECT 1 FROM commesse WHERE codice=?", (codice,)).fetchone()
        if nuova and esiste:
            raise ValueError("questa commessa c'è già")
        if not nuova and not esiste:
            raise ValueError("commessa sconosciuta")
        if nuova:
            c.execute("INSERT INTO commesse(codice, nome, titolo, ordine) VALUES (?,?,?,(SELECT coalesce(max(ordine),0)+1 FROM commesse))", (codice, str(nome).strip()[:120], str(titolo).strip()[:300]))
        else:
            c.execute("UPDATE commesse SET nome=?, titolo=? WHERE codice=?", (str(nome).strip()[:120], str(titolo).strip()[:300], codice))
        _evento(c, chi, None, "commessa nuova" if nuova else "commessa modificata", codice)


# ---------- prezzario ----------
def cerca_prezzario(q="", solo_preferiti=False, limite=40, db=None, commessa=COMMESSA):
    parole = [p for p in re.split(r"\s+", q.strip()) if p][:6]
    cond, par = ["commessa=?"], [commessa]
    for p in parole:
        cond.append("(codice LIKE ? OR descrizione LIKE ? OR nota LIKE ?)")
        par += [f"%{p}%", f"%{p}%", f"%{p}%"]
    if solo_preferiti:
        cond.append("preferito=1")
    sql = "SELECT * FROM prezzario" + (" WHERE " + " AND ".join(cond) if cond else "") + " ORDER BY preferito DESC, (codice LIKE ?) DESC, length(descrizione), codice LIMIT ?"
    with _db(db) as c:
        # prima i preferiti, poi chi ha la parola nel codice, poi le descrizioni più brevi (di solito le più mirate)
        return [dict(r, netto_unitario=netto_unitario(r)) for r in c.execute(sql, [*par, (parole[0] if parole else "") + "%", limite])]


def preferito(codice, si, chi, db=None, commessa=COMMESSA):
    with _db(db) as c:
        if not c.execute("UPDATE prezzario SET preferito=? WHERE commessa=? AND codice=?", (int(bool(si)), commessa, codice)).rowcount:
            raise ValueError("codice sconosciuto")
        _evento(c, chi, None, "preferito" if si else "preferito tolto", f"{commessa} {codice}")


def carica_prezzario(voci, versione, sostituisci=True, db=None, commessa=COMMESSA):
    """voci: lista di dict(codice, descrizione, um, prezzo, sconto1, sconto2, nota?). I preferiti già scelti restano."""
    with _db(db) as c:
        pref = {r[0] for r in c.execute("SELECT codice FROM prezzario WHERE commessa=? AND preferito=1", (commessa,))}
        if sostituisci:
            c.execute("DELETE FROM prezzario WHERE commessa=?", (commessa,))
        for v in voci:
            c.execute("INSERT OR REPLACE INTO prezzario(commessa, codice, descrizione, um, prezzo, sconto1, sconto2, preferito, nota, versione) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (commessa, v["codice"], v["descrizione"], v.get("um", ""), float(v.get("prezzo") or 0), float(v.get("sconto1") or 0), float(v.get("sconto2") or 0),
                       int(v.get("preferito", v["codice"] in pref)), v.get("nota", ""), versione))
        _evento(c, "importazione", None, "prezzario caricato", f"{commessa}: {len(voci)} voci, versione {versione}")
    return len(voci)


def registro(odl_id=None, n=60, db=None):
    with _db(db) as c:
        q, a = (("SELECT * FROM eventi WHERE odl_id=? ORDER BY id DESC LIMIT ?", (odl_id, n)) if odl_id else ("SELECT * FROM eventi ORDER BY id DESC LIMIT ?", (n,)))
        return [dict(r) for r in c.execute(q, a)]


def copia_sicurezza(tenere=30):
    sorgente = DATI / "interventi.db"
    if not sorgente.exists():
        return None
    cartella = DATI / "copie"
    cartella.mkdir(mode=0o700, exist_ok=True)
    dest = cartella / f"interventi-{time.strftime('%Y%m%d')}.db"
    if not dest.exists():
        with sqlite3.connect(sorgente) as a, sqlite3.connect(dest) as b:
            a.backup(b)
    for vecchia in sorted(cartella.glob("interventi-*.db"))[:-tenere]:
        vecchia.unlink()
    return dest


# ---------- avvisi di scadenza ----------
def scadenze_da_avvisare(db=None, adesso=None):
    """ODL che hanno appena raggiunto «urgente» o «scaduto» e per cui non è ancora partito l'avviso di quel livello.
    -> [(odl, livello)] con odl = dict arricchito; chi lo chiama spedisce e poi registra con avviso_inviato()."""
    out = []
    with _db(db) as c:
        fatti = {(r[0], r[1]) for r in c.execute("SELECT odl_id, livello FROM avvisi_scadenza")}
        for o in c.execute("SELECT * FROM odl WHERE ricevuto_il <> '' OR priorita='NSLA'"):
            d = dict(o)
            s = scadenze.calcola(d, adesso)
            if not s or s["livello"] not in ("urgente", "scaduto") or (o["id"], s["livello"]) in fatti:
                continue
            d["scad"] = s
            out.append((d, s["livello"]))
    return out


def avviso_inviato(odl_id, livello, db=None):
    with _db(db) as c:
        c.execute("INSERT OR IGNORE INTO avvisi_scadenza VALUES (?,?,?)", (odl_id, livello, _ora()))
