"""Registro delle autorizzazioni di pagamento (SQLite locale in data/decisioni.db, mai in Mago).

- Ogni decisione riguarda una fattura (partita fornitore) e una commessa (la quota di un responsabile).
  Una nuova decisione sulla stessa quota sostituisce la precedente, che resta nello storico.
- L'amministrazione annota le fatture non autorizzate (presa in carico, risolta); il blocco vero si mette in Mago
  e l'app lo legge (bloccata_mago).
- Le mail (non autorizzate all'amministrazione, solleciti ai capi) finiscono nel registro mail; con invio_mail=false
  (modalità prova) non vengono spedite."""
import json
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path

from pagamenti import aziende

RADICE = Path(__file__).resolve().parent.parent
DB = RADICE / "data/decisioni.db"
CFG = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))
A = CFG["autorizzazioni"]
SENZA_CAPO = CFG["responsabile_senza_capo"]
BLOCCO = threading.Lock()
ESITI = ("autorizzata", "non_autorizzata")

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisioni (id INTEGER PRIMARY KEY, fattura_id INTEGER NOT NULL, commessa TEXT NOT NULL,
  responsabile TEXT NOT NULL, esito TEXT NOT NULL, motivo TEXT, nota TEXT, chi TEXT NOT NULL, postazione TEXT,
  quando TEXT NOT NULL, attiva INTEGER NOT NULL DEFAULT 1, fornitore TEXT, numero TEXT, importo REAL);
CREATE INDEX IF NOT EXISTS i_dec ON decisioni (fattura_id, commessa, attiva);
CREATE TABLE IF NOT EXISTS amministrazione (id INTEGER PRIMARY KEY, fattura_id INTEGER NOT NULL, azione TEXT NOT NULL,
  nota TEXT, chi TEXT NOT NULL, postazione TEXT, quando TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mail (id INTEGER PRIMARY KEY, quando TEXT NOT NULL, destinatario TEXT NOT NULL, oggetto TEXT NOT NULL,
  corpo TEXT NOT NULL, tipo TEXT NOT NULL, fattura_id INTEGER, inviata INTEGER NOT NULL DEFAULT 0, esito_invio TEXT);
CREATE TABLE IF NOT EXISTS solleciti (fattura_id INTEGER NOT NULL, commessa TEXT NOT NULL, tipo TEXT NOT NULL, quando TEXT NOT NULL,
  PRIMARY KEY (fattura_id, commessa, tipo));
"""


def _conn():
    db = aziende.percorso(DB)
    db.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(db, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def _ora():
    return datetime.now().isoformat(timespec="seconds")


def _eur(v):
    return f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def attive():
    """{(fattura_id, commessa): decisione attiva}."""
    with BLOCCO, _conn() as c:
        return {(r["fattura_id"], r["commessa"]): dict(r) for r in c.execute("SELECT * FROM decisioni WHERE attiva = 1")}


def ultime_azioni_amm():
    with BLOCCO, _conn() as c:
        out = {}
        for r in c.execute("SELECT * FROM amministrazione ORDER BY id"):
            out[r["fattura_id"]] = dict(r)
        return out


def stato(fattura, dec, amm, soglia):
    """Stato complessivo di una fattura per capi e amministrazione."""
    if abs(fattura["da_pagare"]) < soglia:
        return "sotto_soglia"
    esiti = [dec.get((fattura["id"], q["commessa"]), {}).get("esito") for q in fattura["commesse"]]
    if "non_autorizzata" in esiti:
        ultima = amm.get(fattura["id"], {}).get("azione")
        if ultima == "risolta":
            return "risolta"
        return "bloccata_in_mago" if fattura["bloccata_mago"] else "da_bloccare"
    if esiti and all(e == "autorizzata" for e in esiti):
        return "autorizzata"
    if any(e == "autorizzata" for e in esiti):
        return "parziale"
    return "da_valutare"


def decidi(fattura, commessa, esito, motivo, nota, chi, postazione):
    """Registra la decisione di `chi` sulla quota `commessa` della fattura (controlli inclusi)."""
    if esito not in ESITI:
        raise ValueError("esito non valido")
    quota = next((q for q in fattura["commesse"] if q["commessa"] == commessa), None)
    if not quota:
        raise ValueError("commessa non presente nella fattura")
    if chi != quota["responsabile"]:
        raise PermissionError(f"questa quota spetta a {quota['responsabile']}")
    motivo, nota = (motivo or "").strip()[:200], (nota or "").strip()[:1000]
    if esito == "non_autorizzata":
        if motivo not in A["motivi_non_autorizzo"]:
            raise ValueError("scegliere il motivo")
        if motivo == "Altro" and not nota:
            raise ValueError("con «Altro» serve una nota che spieghi il motivo")
    with BLOCCO, _conn() as c:
        prec = c.execute("SELECT esito, motivo, nota, chi FROM decisioni WHERE fattura_id = ? AND commessa = ? AND attiva = 1",
                         (fattura["id"], commessa)).fetchone()
        if prec and (prec["esito"], prec["motivo"] or "", prec["nota"] or "", prec["chi"]) == \
                (esito, motivo if esito == "non_autorizzata" else "", nota, chi):
            return False                                   # decisione identica a quella valida (doppio clic): niente di nuovo
        c.execute("UPDATE decisioni SET attiva = 0 WHERE fattura_id = ? AND commessa = ? AND attiva = 1", (fattura["id"], commessa))
        c.execute("INSERT INTO decisioni (fattura_id, commessa, responsabile, esito, motivo, nota, chi, postazione, quando, fornitore, numero, importo) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (fattura["id"], commessa, quota["responsabile"], esito, motivo if esito == "non_autorizzata" else "",
                   nota, chi, postazione, _ora(), fattura["fornitore"], fattura["numero_fornitore"] or fattura["numero"], fattura["da_pagare"]))
        if esito == "non_autorizzata":
            _mail_non_autorizzata(c, fattura, quota, motivo, nota, chi)
    return True


def _mail_non_autorizzata(c, f, q, motivo, nota, chi):
    oggetto = f"Pagamento NON autorizzato: {f['fornitore']} fattura {f['numero_fornitore'] or f['numero']} ({_eur(f['da_pagare'])})"
    corpo = "\n".join([
        f"{chi} non autorizza il pagamento della seguente fattura:", "",
        f"Fornitore: {f['fornitore']} ({f['fornitore_codice']})",
        f"Fattura: n. {f['numero_fornitore']} - protocollo {f['numero']} del {f['data'] or 'n.d.'}",
        f"Da pagare: {_eur(f['da_pagare'])} (IVA compresa) - scadenza {f['scadenza'] or 'n.d.'}",
        f"Commessa: {q['commessa'] or 'senza commessa'} {q['descrizione']} - quota {_eur(q['imponibile'] or 0)}",
        f"Motivo: {motivo}", f"Nota: {nota or '-'}", "",
        "Da bloccare in Mago (blocco pagamento). L'app SICIET Pagamenti Fornitori segnerà la fattura come «bloccata in Mago» appena lo legge."])
    _registra_mail(c, A["mail_amministrazione"], oggetto, corpo, "non_autorizzata", f["id"])


def _registra_mail(c, destinatario, oggetto, corpo, tipo, fattura_id):
    inviata, esito = 0, "modalità prova: non inviata" if not A.get("invio_mail") else "in attesa di invio"
    c.execute("INSERT INTO mail (quando, destinatario, oggetto, corpo, tipo, fattura_id, inviata, esito_invio) VALUES (?,?,?,?,?,?,?,?)",
              (_ora(), destinatario, oggetto, corpo, tipo, fattura_id, inviata, esito))


def azione_amministrazione(fattura_id, azione, nota, chi, postazione):
    if chi != SENZA_CAPO:
        raise PermissionError("riservato all'Amministrazione")
    if azione not in ("presa_in_carico", "risolta", "riaperta", "nota"):
        raise ValueError("azione non valida")
    with BLOCCO, _conn() as c:
        c.execute("INSERT INTO amministrazione (fattura_id, azione, nota, chi, postazione, quando) VALUES (?,?,?,?,?,?)",
                  (int(fattura_id), azione, (nota or "").strip()[:1000], chi, postazione, _ora()))


def storico(fattura_id):
    with BLOCCO, _conn() as c:
        return dict(decisioni=[dict(r) for r in c.execute("SELECT * FROM decisioni WHERE fattura_id = ? ORDER BY id DESC", (int(fattura_id),))],
                    amministrazione=[dict(r) for r in c.execute("SELECT * FROM amministrazione WHERE fattura_id = ? ORDER BY id DESC", (int(fattura_id),))],
                    mail=[dict(r) for r in c.execute("SELECT * FROM mail WHERE fattura_id = ? ORDER BY id DESC", (int(fattura_id),))])


def registro_mail(n=200):
    with BLOCCO, _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM mail ORDER BY id DESC LIMIT ?", (n,))]


def solleciti(fatture, soglia, oggi=None):
    """Da chiamare dopo ogni estrazione. Per ogni quota di un capo ancora da valutare, sopra soglia:
    «nuova» la prima volta che compare (non al primo avvio: le fatture già presenti fanno da base) e un sollecito
    a N giorni dalla scadenza (solleciti_giorni_prima). Ogni avviso si registra una sola volta."""
    oggi = oggi or date.today()
    dec = attive()
    nuove = 0
    with BLOCCO, _conn() as c:
        primo_avvio = c.execute("SELECT COUNT(*) FROM solleciti").fetchone()[0] == 0
        for f in fatture:
            if abs(f["da_pagare"]) < soglia:
                continue
            for q in f["commesse"]:
                if not q.get("capo") or (f["id"], q["commessa"]) in dec:
                    continue
                tipi = []
                visto = c.execute("SELECT 1 FROM solleciti WHERE fattura_id = ? AND commessa = ? AND tipo = 'vista'", (f["id"], q["commessa"])).fetchone()
                if not visto:
                    c.execute("INSERT INTO solleciti VALUES (?,?,?,?)", (f["id"], q["commessa"], "vista", _ora()))
                    if not primo_avvio:
                        tipi.append(("nuova", "Nuova fattura da autorizzare"))
                g = f.get("giorni_alla_scadenza")
                for n in sorted(A["solleciti_giorni_prima"], reverse=True):
                    if g is not None and 0 <= g <= n and not f.get("scadenza_sospetta"):
                        tipi.append((f"meno{n}", f"Sollecito: scade tra {g} giorni"))
                for tipo, titolo in tipi:
                    if c.execute("SELECT 1 FROM solleciti WHERE fattura_id = ? AND commessa = ? AND tipo = ?", (f["id"], q["commessa"], tipo)).fetchone():
                        continue
                    c.execute("INSERT INTO solleciti VALUES (?,?,?,?)", (f["id"], q["commessa"], tipo, _ora()))
                    corpo = "\n".join([f"{titolo}.", "", f"Fornitore: {f['fornitore']}", f"Fattura: n. {f['numero_fornitore']} del {f['data'] or 'n.d.'}",
                                       f"Da pagare: {_eur(f['da_pagare'])} - scadenza {f['scadenza'] or 'n.d.'}",
                                       f"Commessa: {q['commessa']} {q['descrizione']}", "",
                                       "Aprire SICIET Pagamenti Fornitori per autorizzare o non autorizzare il pagamento."])
                    _registra_mail(c, f"{q['responsabile']} (indirizzo da AD)", f"{titolo}: {f['fornitore']} {f['numero_fornitore']}", corpo, tipo, f["id"])
                    nuove += 1
    return nuove
