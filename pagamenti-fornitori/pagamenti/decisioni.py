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
CREATE TABLE IF NOT EXISTS riassegnazioni (commessa TEXT PRIMARY KEY, responsabile TEXT NOT NULL, originale TEXT, nota TEXT,
  chi TEXT NOT NULL, postazione TEXT, quando TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS riassegnazioni_storico (id INTEGER PRIMARY KEY, commessa TEXT NOT NULL, da_responsabile TEXT, a_responsabile TEXT,
  nota TEXT, chi TEXT NOT NULL, postazione TEXT, quando TEXT NOT NULL);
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


def riassegnazioni():
    """{commessa: riga}: capo scelto da Direzione/Amministrazione al posto di quello di Mago."""
    with BLOCCO, _conn() as c:
        return {r["commessa"]: dict(r) for r in c.execute("SELECT * FROM riassegnazioni")}


def applica_riassegnazioni(fatture):
    """Cambia sul posto il responsabile delle quote riassegnate (vale per decisioni, viste dei capi e solleciti)."""
    r = riassegnazioni()
    if not r:
        return fatture
    for f in fatture:
        for q in f["commesse"]:
            x = r.get(q["commessa"]) if q.get("commessa") else None
            if x:
                q["responsabile_mago"] = q["responsabile"]
                q["responsabile"], q["capo"], q["riassegnata"] = x["responsabile"], x["responsabile"] != SENZA_CAPO, True
        f["responsabili"] = sorted({q["responsabile"] for q in f["commesse"]})
    return fatture


def riassegna(commessa, responsabile, validi, originale, nota, chi, postazione):
    """Imposta il responsabile di una commessa. `responsabile` vuoto o uguale all'originale di Mago: torna quello di Mago.
    `validi`: i nomi ammessi (quelli che compaiono nei dati, più l'Amministrazione)."""
    commessa = (commessa or "").strip()
    if not commessa:
        raise ValueError("commessa mancante")
    responsabile = (responsabile or "").strip()
    if responsabile and responsabile != originale and responsabile not in validi:
        raise ValueError("responsabile non valido")
    with BLOCCO, _conn() as c:
        prima = c.execute("SELECT responsabile FROM riassegnazioni WHERE commessa = ?", (commessa,)).fetchone()
        da = prima["responsabile"] if prima else originale
        if not responsabile or responsabile == originale:
            c.execute("DELETE FROM riassegnazioni WHERE commessa = ?", (commessa,))
            a = originale
        else:
            c.execute("INSERT INTO riassegnazioni (commessa, responsabile, originale, nota, chi, postazione, quando) VALUES (?,?,?,?,?,?,?) "
                      "ON CONFLICT(commessa) DO UPDATE SET responsabile=excluded.responsabile, nota=excluded.nota, chi=excluded.chi, "
                      "postazione=excluded.postazione, quando=excluded.quando",
                      (commessa, responsabile, originale, (nota or "").strip()[:500], chi, postazione, _ora()))
            a = responsabile
        c.execute("INSERT INTO riassegnazioni_storico (commessa, da_responsabile, a_responsabile, nota, chi, postazione, quando) VALUES (?,?,?,?,?,?,?)",
                  (commessa, da, a, (nota or "").strip()[:500], chi, postazione, _ora()))


def storico(fattura_id):
    with BLOCCO, _conn() as c:
        return dict(decisioni=[dict(r) for r in c.execute("SELECT * FROM decisioni WHERE fattura_id = ? ORDER BY id DESC", (int(fattura_id),))],
                    amministrazione=[dict(r) for r in c.execute("SELECT * FROM amministrazione WHERE fattura_id = ? ORDER BY id DESC", (int(fattura_id),))],
                    mail=[dict(r) for r in c.execute("SELECT * FROM mail WHERE fattura_id = ? ORDER BY id DESC", (int(fattura_id),))])


def registro_mail(n=200):
    with BLOCCO, _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM mail ORDER BY id DESC LIMIT ?", (n,))]


def solleciti(fatture, soglia, oggi=None):
    """Da chiamare dopo ogni estrazione. Conta la data di SCADENZA: per ogni capo, una sola mail riepilogativa quando
    delle sue partite (sopra soglia, non ancora decise, scadenza non sospetta) arrivano a solleciti_giorni_prima giorni
    dalla scadenza (15 e 7). Ogni partita riceve ciascun avviso una sola volta; se è già a meno di 7 giorni al primo
    controllo, riceve solo l'avviso più stretto. Ritorna il numero di mail registrate."""
    applica_riassegnazioni(fatture)
    oggi = oggi or date.today()
    soglie = sorted(A["solleciti_giorni_prima"], reverse=True)          # [15, 7]
    dec = attive()
    per_capo = {}
    with BLOCCO, _conn() as c:
        for f in fatture:
            g = f.get("giorni_alla_scadenza")
            if abs(f["da_pagare"]) < soglia or g is None or g < 0 or f.get("scadenza_sospetta"):
                continue
            for q in f["commesse"]:
                if not q.get("capo") or (f["id"], q["commessa"]) in dec:
                    continue
                dentro = [n for n in soglie if g <= n]
                if not dentro:
                    continue
                fatti = {r[0] for r in c.execute("SELECT tipo FROM solleciti WHERE fattura_id = ? AND commessa = ?", (f["id"], q["commessa"]))}
                dovuti = [n for n in dentro if f"avviso{n}" not in fatti]
                if not dovuti:
                    continue
                stretto = min(dentro)
                for n in dovuti:                                              # registra anche quelli più larghi, già superati
                    c.execute("INSERT OR IGNORE INTO solleciti VALUES (?,?,?,?)", (f["id"], q["commessa"], f"avviso{n}", _ora()))
                per_capo.setdefault(q["responsabile"], []).append((stretto, g, f, q))
        for capo, righe in per_capo.items():
            righe.sort(key=lambda r: (r[0], r[1]))
            blocchi = []
            for n in sorted({r[0] for r in righe}):
                blocchi += ["", f"Scadenza entro {n} giorni:" if n != min(soglie) else f"Scadenza entro {n} giorni (promemoria):"]
                for _, g, f, q in [r for r in righe if r[0] == n]:
                    blocchi.append(f"- {f['scadenza']}: {f['fornitore']}, fattura n. {f['numero_fornitore'] or f['numero']} del {f['data'] or 'n.d.'}, "
                                   f"{_eur(f['da_pagare'])} - commessa {q['commessa']} {q['descrizione']}")
            corpo = "\n".join([(f"C'è 1 partita fornitore da confermare per le tue commesse." if len(righe) == 1 else f"Ci sono {len(righe)} partite fornitori da confermare per le tue commesse."), *blocchi, "",
                               "Apri SICIET Pagamenti Fornitori per autorizzare o non autorizzare il pagamento:", A.get("indirizzo_pagina", ""),
                               "(accedi con il tuo utente di dominio)"])
            _registra_mail(c, f"{capo} (indirizzo da AD)", ("1 partita da confermare in scadenza" if len(righe) == 1 else f"{len(righe)} partite da confermare in scadenza"), corpo, "avviso_scadenze", righe[0][2]["id"])
    return len(per_capo)
