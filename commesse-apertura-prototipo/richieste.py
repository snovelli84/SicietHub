"""Richieste dei capi commessa all'Amministrazione, al posto delle mail:
- apertura di una nuova commessa (cliente, lavoro, offerta/ordine, importo, team proposto);
- comunicazione a fatturare (commessa + importo + nota; nessuna gestione dei SAL).
Stati: inviata -> in_lavorazione -> evasa (aperta/fatturata, con codice o numero fattura) | rifiutata (con motivo).
Le tabelle stanno nello stesso archivio SQLite delle schede (archivio._db)."""
import json
import re
import sys
import uuid
from pathlib import Path

import archivio

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "design"))
import posta  # noqa: E402

TIPI = {"apertura": "Richiesta apertura commessa", "fatturare": "Comunicazione a fatturare"}
STATI = ("inviata", "in_lavorazione", "evasa", "rifiutata")
ESITO = {"apertura": "aperta", "fatturare": "fatturata"}
DEST_AMM = ["simone.novelli@siciet.it"]                 # sovrascrivibile in posta.local.json: richieste_destinatari
URL = "https://hub.siciet.it:8448/richieste"
CAMPI = {"apertura": ("cliente", "lavoro", "riferimento", "importo", "capo", "team", "note"),
         "fatturare": ("commessa", "importo", "note")}


def _tabella(c):
    c.executescript("""CREATE TABLE IF NOT EXISTS richieste(id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL, stato TEXT NOT NULL DEFAULT 'inviata',
        dati TEXT NOT NULL, creata_il TEXT NOT NULL, creata_da TEXT NOT NULL, capo TEXT NOT NULL DEFAULT '',
        gestita_il TEXT, gestita_da TEXT, esito TEXT NOT NULL DEFAULT '', nota TEXT NOT NULL DEFAULT '');""")


def _tabella_allegati(c):
    c.executescript("""CREATE TABLE IF NOT EXISTS richieste_allegati(id INTEGER PRIMARY KEY AUTOINCREMENT, rid INTEGER NOT NULL, nome TEXT NOT NULL,
        file TEXT NOT NULL, dimensione INTEGER NOT NULL, caricato_il TEXT NOT NULL, caricato_da TEXT NOT NULL DEFAULT '', importato_il TEXT);
        CREATE INDEX IF NOT EXISTS richieste_allegati_rid ON richieste_allegati(rid);""")


def _conn(db=None):
    c = archivio._db(db)
    _tabella(c)
    _tabella_allegati(c)
    return c


def _num(v):
    try:
        x = float(str(v).replace(".", "").replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        return None
    return round(x, 2) if x > 0 else None


def _riga(r):
    d = dict(r)
    d["dati"] = json.loads(d["dati"])
    return d


def _pulisci(tipo, dati, capo):
    """-> (dati puliti, capo, errore)."""
    p = {k: " ".join(str(dati.get(k) or "").split())[:600 if k in ("note", "team", "lavoro") else 120] for k in CAMPI[tipo]}
    p["importo"] = _num(dati.get("importo"))
    if p["importo"] is None:
        return None, capo, "Indica l'importo (maggiore di zero)."
    obbl = ("cliente", "lavoro") if tipo == "apertura" else ("commessa",)
    if any(not p[k] for k in obbl):
        return None, capo, "Compila i campi obbligatori."
    if tipo == "apertura":
        p["capo"] = p["capo"] or capo
        capo = p["capo"]
    return p, capo, None


def crea(tipo, dati, chi, capo, db=None):
    """-> (id, errore)."""
    if tipo not in TIPI:
        return None, "Tipo di richiesta sconosciuto."
    p, capo, err = _pulisci(tipo, dati, capo)
    if err:
        return None, err
    with _conn(db) as c:
        cur = c.execute("INSERT INTO richieste(tipo,dati,creata_il,creata_da,capo) VALUES(?,?,?,?,?)",
                        (tipo, json.dumps(p, ensure_ascii=False), archivio._ora(), chi, capo))
        archivio._evento(c, chi, None, f"richiesta_{tipo}", f"#{cur.lastrowid}")
        return cur.lastrowid, None


def modifica(rid, dati, capo, db=None, chi=""):
    """Il richiedente (o l'Amministrazione) corregge una richiesta non ancora presa in carico. -> (richiesta, errore)."""
    r = leggi(rid, db)
    if not r:
        return None, "Richiesta non trovata."
    if r["stato"] != "inviata":
        return None, "La richiesta è già stata presa in carico: chiedi all'Amministrazione di modificarla o di rifiutarla."
    p, capo, err = _pulisci(r["tipo"], dati, capo or r["capo"])
    if err:
        return None, err
    with _conn(db) as c:
        c.execute("UPDATE richieste SET dati=?, capo=? WHERE id=?", (json.dumps(p, ensure_ascii=False), capo, rid))
        archivio._evento(c, chi, None, f"richiesta_{r['tipo']}_modificata", f"#{rid}")
    return leggi(rid, db), None


def elimina(rid, chi, db=None):
    """Toglie una richiesta non ancora presa in carico. -> (richiesta tolta, errore)."""
    r = leggi(rid, db)
    if not r:
        return None, "Richiesta non trovata."
    if r["stato"] != "inviata":
        return None, "La richiesta è già stata presa in carico: chiedi all'Amministrazione di rifiutarla."
    with _conn(db) as c:
        for a in c.execute("SELECT file FROM richieste_allegati WHERE rid=?", (rid,)).fetchall():
            try:
                (archivio.DATI / "allegati-richieste" / a["file"]).unlink()
            except OSError:
                pass
        c.execute("DELETE FROM richieste_allegati WHERE rid=?", (rid,))
        c.execute("DELETE FROM richieste WHERE id=?", (rid,))
        archivio._evento(c, chi, None, f"richiesta_{r['tipo']}_eliminata", f"#{rid} {descrizione(r)}")
    return r, None


# ---------- documenti allegati alla richiesta (offerta, ordine, benestare…) ----------
MAX_PER_RICHIESTA = 12


def _vista_all(r):
    return dict(id=r["id"], rid=r["rid"], nome=r["nome"], dimensione=r["dimensione"], caricato_il=r["caricato_il"],
                caricato_da=r["caricato_da"], importato=bool(r["importato_il"]))


def allega(rid, nome, dati, chi, db=None):
    r = leggi(rid, db)
    if not r:
        raise ValueError("richiesta non trovata")
    nome = archivio.nome_sicuro(nome)
    ext = Path(nome).suffix.lower()
    if ext not in archivio.ESTENSIONI:
        raise ValueError(f"tipo di file non ammesso ({ext or 'senza estensione'})")
    if not dati:
        raise ValueError("file vuoto")
    if len(dati) > archivio.MAX_ALLEGATO:
        raise ValueError("file troppo grande (massimo 50 MB)")
    rel = f"{rid}/{uuid.uuid4().hex[:12]}{ext}"
    dest = archivio.DATI / "allegati-richieste" / rel
    with _conn(db) as c:
        if c.execute("SELECT COUNT(*) FROM richieste_allegati WHERE rid=?", (rid,)).fetchone()[0] >= MAX_PER_RICHIESTA:
            raise ValueError(f"al massimo {MAX_PER_RICHIESTA} documenti per richiesta")
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest.write_bytes(dati)
        cur = c.execute("INSERT INTO richieste_allegati(rid, nome, file, dimensione, caricato_il, caricato_da) VALUES (?,?,?,?,?,?)",
                        (rid, nome, rel, len(dati), archivio._ora(), chi))
        archivio._evento(c, chi, None, f"richiesta_{r['tipo']}_allegato", f"#{rid} {nome}")
        return _vista_all(c.execute("SELECT * FROM richieste_allegati WHERE id=?", (cur.lastrowid,)).fetchone())


def allegato(aid, db=None):
    """-> (vista, percorso, richiesta) o None."""
    with _conn(db) as c:
        a = c.execute("SELECT * FROM richieste_allegati WHERE id=?", (aid,)).fetchone()
    if not a:
        return None
    return _vista_all(a), archivio.DATI / "allegati-richieste" / a["file"], leggi(a["rid"], db)


def togli_allegato(aid, chi, db=None):
    x = allegato(aid, db)
    if not x:
        raise ValueError("documento non trovato")
    with _conn(db) as c:
        c.execute("DELETE FROM richieste_allegati WHERE id=?", (aid,))
        archivio._evento(c, chi, None, "richiesta_allegato_tolto", f"#{x[0]['rid']} {x[0]['nome']}")
    try:
        x[1].unlink()
    except OSError:
        pass
    return x[2]


def da_importare(codice, db=None):
    """Documenti delle richieste di apertura chiuse col codice di questa commessa e non ancora portati nella scheda."""
    with _conn(db) as c:
        rid = [r["id"] for r in c.execute("SELECT id FROM richieste WHERE tipo='apertura' AND upper(esito)=?", (codice.upper(),))]
        if not rid:
            return []
        q = "SELECT * FROM richieste_allegati WHERE importato_il IS NULL AND rid IN (%s) ORDER BY id" % ",".join(str(i) for i in rid)
        return [_vista_all(a) for a in c.execute(q)]


def importa_in_scheda(codice, chi, db=None):
    """Porta nella scheda di apertura i documenti allegati alla richiesta del capo: una riga della tabella documenti ciascuno."""
    sc = archivio.leggi(codice, db)
    if not sc:
        raise ValueError("scheda non salvata")
    doc = list(sc["dati"].get("doc") or [])
    n = 0
    for a in da_importare(codice, db):
        if len(doc) >= 14:
            break
        _, path, _r = allegato(a["id"], db)
        if not path.exists():
            continue
        nome = a["nome"].lower()
        tipo = next((t for t in ("Offerta", "Ordine", "Contratto") if t.lower() in nome), "")
        doc.append(dict(tipo=tipo, data="", num="", note=""))
        archivio.aggiungi_allegato(codice, a["nome"], len(doc) - 1, path.read_bytes(), chi, db)
        with _conn(db) as c:
            c.execute("UPDATE richieste_allegati SET importato_il=? WHERE id=?", (archivio._ora(), a["id"]))
        n += 1
    archivio.salva(codice, {"doc": doc}, chi, True, db)
    return n


def mail_cambio(r, azione, chi):
    """-> (destinatari, oggetto, testo): all'Amministrazione, quando il capo modifica o ritira una richiesta."""
    dest = posta.carica().get("richieste_destinatari") or DEST_AMM
    righe = [f"{k}: {v}" for k, v in r["dati"].items() if v not in ("", None) and k != "importo"]
    testo = [f"{chi} ha {azione} la richiesta #{r['id']} ({TIPI[r['tipo']].lower()}).", "", descrizione(r)]
    if azione == "modificato":
        testo += ["", *righe, "", "Gestiscila qui:", URL]
    return dest, f"{TIPI[r['tipo']]} {azione}: {descrizione(r)}", "\n".join(testo)


def elenco(tipo, nome=None, stessa=None, db=None):
    """Tutte (amministrazione) o solo quelle di `nome` (stessa(a,b) dice se due nomi sono la stessa persona)."""
    with _conn(db) as c:
        righe = [_riga(r) for r in c.execute("SELECT * FROM richieste WHERE tipo=? ORDER BY id DESC LIMIT 500", (tipo,))]
        tutti = [_vista_all(a) for a in c.execute("SELECT * FROM richieste_allegati WHERE rid IN (%s) ORDER BY id" % ",".join(str(r["id"]) for r in righe) or "0")] if righe else []
    for r in righe:
        r["allegati"] = [a for a in tutti if a["rid"] == r["id"]]
    return righe if nome is None else [r for r in righe if stessa(nome, r["capo"]) or stessa(nome, r["creata_da"])]


def leggi(rid, db=None):
    with _conn(db) as c:
        r = c.execute("SELECT * FROM richieste WHERE id=?", (rid,)).fetchone()
    return _riga(r) if r else None


def cambia_stato(rid, stato, esito, nota, chi, db=None):
    """Solo l'Amministrazione. «evasa» vuole l'esito (codice commessa / numero fattura), «rifiutata» il motivo."""
    if stato not in STATI[1:]:
        return None, "Stato non valido."
    esito, nota = " ".join((esito or "").split())[:80], " ".join((nota or "").split())[:400]
    if stato == "rifiutata" and not nota:
        return None, "Scrivi il motivo del rifiuto."
    r = leggi(rid, db)
    if not r:
        return None, "Richiesta non trovata."
    if r["tipo"] == "apertura" and stato == "evasa" and not esito:
        return None, "Indica il codice della commessa aperta."
    if r["tipo"] == "apertura" and esito and not re.fullmatch(r"S\d{4}", esito.upper()):
        return None, "Il codice commessa è del tipo S2060."
    if r["tipo"] == "apertura":
        esito = esito.upper()
    with _conn(db) as c:
        c.execute("UPDATE richieste SET stato=?, esito=?, nota=?, gestita_il=?, gestita_da=? WHERE id=?",
                  (stato, esito, nota, archivio._ora(), chi, rid))
        archivio._evento(c, chi, None, f"richiesta_{r['tipo']}_{stato}", f"#{rid} {esito}")
    return leggi(rid, db), None


def descrizione(r):
    d = r["dati"]
    eur = f"{d['importo']:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")
    if r["tipo"] == "apertura":
        return f"{d['cliente']} - {d['lavoro']} ({eur})"
    return f"commessa {d['commessa']}, {eur}"


def mail_nuova(r):
    """-> (destinatari, oggetto, testo): all'Amministrazione."""
    dest = posta.carica().get("richieste_destinatari") or DEST_AMM
    righe = [f"{k}: {v}" for k, v in r["dati"].items() if v not in ("", None) and k != "importo"]
    testo = "\n".join([f"{r['creata_da']} ha inviato: {TIPI[r['tipo']]}.", "", descrizione(r), "", *righe, "",
                       "Gestiscila qui:", URL, "(accedi con il tuo utente di dominio)"])
    return dest, f"{TIPI[r['tipo']]}: {descrizione(r)}", testo


def mail_esito(r):
    """-> (nome capo, oggetto, testo): al richiedente, quando cambia stato."""
    quando = {"in_lavorazione": "è stata presa in carico" + (f": commessa {r['esito']} aperta in Mago, ora completo l'apertura in SICIET Commesse" if r["esito"] else ""), "evasa": f"è stata {ESITO[r['tipo']]}" +
              (f" ({r['esito']})" if r["esito"] else ""), "rifiutata": "non è stata accettata"}[r["stato"]]
    testo = [f"La tua richiesta ({TIPI[r['tipo']].lower()}: {descrizione(r)}) {quando}."]
    if r["nota"]:
        testo.append(f"Nota: {r['nota']}")
    testo += ["", "Le tue richieste:", URL]
    return r["capo"] or r["creata_da"], f"{TIPI[r['tipo']]}: {quando}", "\n".join(testo)


def conteggi(db=None):
    """Richieste ancora da gestire per tipo (inviate o in lavorazione): i numeri sulle schede dell'Amministrazione."""
    with _conn(db) as c:
        return {t: c.execute("SELECT COUNT(*) FROM richieste WHERE tipo=? AND stato IN ('inviata','in_lavorazione')", (t,)).fetchone()[0]
                for t in TIPI}


def chiudi_per_codice(codice, db=None):
    """Quando la commessa risulta creata in SICIET Commesse, le richieste di apertura collegate a quel codice
    (presa in carico con il codice di Mago) si chiudono da sole. Il capo ha già la mail «Nuova commessa»: qui non ne parte un'altra.
    -> lista di id chiusi."""
    chiuse = []
    with _conn(db) as c:
        for r in c.execute("SELECT id FROM richieste WHERE tipo='apertura' AND stato IN ('inviata','in_lavorazione') AND esito=?", (codice.upper(),)).fetchall():
            c.execute("UPDATE richieste SET stato='evasa', gestita_il=?, gestita_da='sistema' WHERE id=?", (archivio._ora(), r["id"]))
            archivio._evento(c, "sistema", codice, "richiesta_apertura_evasa", f"#{r['id']} chiusa: commessa creata")
            chiuse.append(r["id"])
    return chiuse


def controlla_fatture(fatture_dopo, db=None):
    """Chiude da sole le comunicazioni a fatturare quando in Mago compare la fattura emessa dall'Amministrazione.
    fatture_dopo(commessa, da_iso) -> [(numero, data_iso, importo)] delle fatture/acconti sulla commessa (e varianti) registrati dopo `da_iso`,
    dalla più vecchia. Una fattura chiude una sola richiesta (la più vecchia della commessa). Se l'importo è diverso lo si scrive
    nell'esito, ma la richiesta si chiude lo stesso: la fattura c'è. -> lista di (id richiesta, esito)."""
    fatte, usate = [], set()
    with _conn(db) as c:
        aperte = [_riga(x) for x in c.execute("SELECT * FROM richieste WHERE tipo='fatturare' AND stato IN ('inviata','in_lavorazione') ORDER BY id")]
    for r in aperte:
        for num, data, imp in fatture_dopo(r["dati"]["commessa"], r["creata_il"]):
            if (r["dati"]["commessa"], num) in usate:
                continue
            usate.add((r["dati"]["commessa"], num))
            diverso = abs(imp - r["dati"]["importo"]) > max(1.0, r["dati"]["importo"] * 0.01)
            esito = f"fattura {num} del {data[8:10]}/{data[5:7]}/{data[:4]}" + (f", {imp:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".") if diverso else "")
            r2, err = cambia_stato(r["id"], "evasa", esito, "", "sistema", db)
            if r2:
                fatte.append((r["id"], r2))
            break
    return fatte
