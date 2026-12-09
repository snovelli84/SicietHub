"""Richieste dei capi commessa all'Amministrazione, al posto delle mail:
- apertura di una nuova commessa (cliente, lavoro, offerta/ordine, importo, team proposto);
- comunicazione a fatturare (commessa + importo + nota; nessuna gestione dei SAL).
Stati: inviata -> in_lavorazione -> evasa (aperta/fatturata, con codice o numero fattura) | rifiutata (con motivo).
Le tabelle stanno nello stesso archivio SQLite delle schede (archivio._db)."""
import json
import re
import sys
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


def _conn(db=None):
    c = archivio._db(db)
    _tabella(c)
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


def crea(tipo, dati, chi, capo, db=None):
    """-> (id, errore)."""
    if tipo not in TIPI:
        return None, "Tipo di richiesta sconosciuto."
    p = {k: " ".join(str(dati.get(k) or "").split())[:600 if k in ("note", "team", "lavoro") else 120] for k in CAMPI[tipo]}
    p["importo"] = _num(dati.get("importo"))
    if p["importo"] is None:
        return None, "Indica l'importo (maggiore di zero)."
    obbl = ("cliente", "lavoro") if tipo == "apertura" else ("commessa",)
    if any(not p[k] for k in obbl):
        return None, "Compila i campi obbligatori."
    if tipo == "apertura":
        p["capo"] = p["capo"] or capo
        capo = p["capo"]
    with _conn(db) as c:
        cur = c.execute("INSERT INTO richieste(tipo,dati,creata_il,creata_da,capo) VALUES(?,?,?,?,?)",
                        (tipo, json.dumps(p, ensure_ascii=False), archivio._ora(), chi, capo))
        archivio._evento(c, chi, None, f"richiesta_{tipo}", f"#{cur.lastrowid}")
        return cur.lastrowid, None


def elenco(tipo, nome=None, stessa=None, db=None):
    """Tutte (amministrazione) o solo quelle di `nome` (stessa(a,b) dice se due nomi sono la stessa persona)."""
    with _conn(db) as c:
        righe = [_riga(r) for r in c.execute("SELECT * FROM richieste WHERE tipo=? ORDER BY id DESC LIMIT 500", (tipo,))]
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
