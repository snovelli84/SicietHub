"""Documenti dei subappaltatori e semaforo di ogni fattura (SQLite locale data/documenti.db, file in data/documenti/).

Perché: chi committe un subappalto risponde in solido con il subappaltatore di retribuzioni, contributi e premi (art. 29 D.Lgs. 276/2003,
art. 35 c. 28 DL 223/2006 per le ritenute) e deve poter dimostrare di aver verificato prima di pagare.
- Un fornitore è «soggetto» al controllo se la fattura ha righe in reverse charge (RC22), salvo eccezioni impostate a mano.
- I documenti stanno sul FORNITORE (partita IVA). Quelli a scadenza (DURC, DURF, polizza…) valgono per tutte le sue fatture finché sono validi;
  quelli mensili (LUL, F24/Uniemens) vanno collegati alla singola fattura.
- Semaforo: verde = documenti in regola e conferma del capo commessa; arancione = manca qualcosa; rosso = documento scaduto o non valido,
  o fattura non autorizzata dal capo (bloccata). Solo Amministrazione e Direzione vedono e gestiscono i documenti."""
import hashlib
import json
import re
import sqlite3
import threading
import calendar
from datetime import date, datetime, timedelta
from pathlib import Path

from pagamenti import aziende

RADICE = Path(__file__).resolve().parent.parent
DB = RADICE / "data/documenti.db"
CARTELLA = RADICE / "data/documenti"
CFG = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))["subappalto"]
TIPI = {t["id"]: t for t in CFG["tipi_documento"]}
ESTENSIONI = {".pdf", ".jpg", ".jpeg", ".png", ".zip", ".p7m", ".xlsx", ".csv", ".txt"}
MAX_BYTE = 25 * 1024 * 1024
BLOCCO = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS documenti (id INTEGER PRIMARY KEY, piva TEXT NOT NULL, fornitore TEXT, tipo TEXT NOT NULL, periodo TEXT,
  emesso_il TEXT, valido_fino TEXT, nome TEXT NOT NULL, estensione TEXT NOT NULL, dimensione INTEGER NOT NULL, file TEXT NOT NULL,
  sha256 TEXT NOT NULL, nota TEXT, stato TEXT NOT NULL DEFAULT 'valido', motivo TEXT, chi TEXT NOT NULL, postazione TEXT, quando TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS i_doc ON documenti (piva, tipo, stato);
CREATE TABLE IF NOT EXISTS doc_fatture (fattura_id INTEGER NOT NULL, doc_id INTEGER NOT NULL, chi TEXT, quando TEXT, PRIMARY KEY (fattura_id, doc_id));
CREATE TABLE IF NOT EXISTS regime (piva TEXT PRIMARY KEY, soggetto INTEGER, extra TEXT, nota TEXT, chi TEXT NOT NULL, quando TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS avvisi (doc_id INTEGER NOT NULL, tipo TEXT NOT NULL, quando TEXT NOT NULL, PRIMARY KEY (doc_id, tipo));
CREATE TABLE IF NOT EXISTS registro (id INTEGER PRIMARY KEY, quando TEXT NOT NULL, chi TEXT NOT NULL, postazione TEXT, azione TEXT NOT NULL,
  piva TEXT, fattura_id INTEGER, doc_id INTEGER, dettaglio TEXT);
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


def _cartella():
    return aziende.percorso(CARTELLA / "x").parent


def _log(c, chi, post, azione, piva=None, fattura=None, doc=None, dettaglio=None):
    c.execute("INSERT INTO registro (quando, chi, postazione, azione, piva, fattura_id, doc_id, dettaglio) VALUES (?,?,?,?,?,?,?,?)",
              (_ora(), chi, post, azione, piva, fattura, doc, dettaglio))


def aggiungi_mesi(d, n):
    m = d.month - 1 + n
    a, mese = d.year + m // 12, m % 12 + 1
    return date(a, mese, min(d.day, calendar.monthrange(a, mese)[1]))


def scadenza_calcolata(tipo, emesso_il):
    """Fine validità = emissione + durata del tipo (DURC 120 gg, DURF 4 mesi, visura 6 mesi); None se non prevista."""
    t = TIPI[tipo]
    e = date.fromisoformat(emesso_il)
    if t.get("durata_giorni"):
        return (e + timedelta(days=t["durata_giorni"])).isoformat()
    if t.get("durata_mesi"):
        return aggiungi_mesi(e, t["durata_mesi"]).isoformat()
    return None


# ---- fornitori soggetti ------------------------------------------------------------------------------
def regimi():
    with BLOCCO, _conn() as c:
        out = {}
        for r in c.execute("SELECT * FROM regime"):
            d = dict(r)
            d["extra"] = json.loads(d["extra"] or "[]")
            out[r["piva"]] = d
        return out


def soggetta(f, reg):
    """La fattura va controllata? reverse charge, salvo eccezione (o forzatura) impostata per il fornitore."""
    piva = f.get("fornitore_piva") or ""
    if not piva:
        return False
    r = reg.get(piva)
    if r and r["soggetto"] is not None:
        return bool(r["soggetto"])
    if piva in CFG["piva_escluse"]:
        return False
    return bool(f.get("reverse_charge"))


def imposta_regime(piva, soggetto, extra, nota, chi, post):
    piva = re.sub(r"\W", "", piva or "").upper()
    if not piva:
        raise ValueError("partita IVA mancante")
    extra = [e for e in (extra or []) if e in TIPI]
    if soggetto not in (None, True, False):
        raise ValueError("valore non valido")
    with BLOCCO, _conn() as c:
        c.execute("INSERT INTO regime (piva, soggetto, extra, nota, chi, quando) VALUES (?,?,?,?,?,?) ON CONFLICT(piva) DO UPDATE SET "
                  "soggetto=excluded.soggetto, extra=excluded.extra, nota=excluded.nota, chi=excluded.chi, quando=excluded.quando",
                  (piva, None if soggetto is None else int(soggetto), json.dumps(extra), (nota or "")[:300], chi, _ora()))
        _log(c, chi, post, "regime", piva=piva, dettaglio=json.dumps(dict(soggetto=soggetto, extra=extra, nota=(nota or "")[:300]), ensure_ascii=False))


def richiesti(piva, reg):
    """Tipi di documento da avere per questo fornitore: quelli «si» + i «dipende» attivati a mano."""
    extra = set((reg.get(piva) or {}).get("extra", []))
    return [t for t in CFG["tipi_documento"] if t["richiesto"] == "si" or (t["richiesto"] == "dipende" and t["id"] in extra)]


# ---- documenti -----------------------------------------------------------------------------------
def _pubblico(r, collegati=()):
    d = {k: r[k] for k in ("id", "tipo", "periodo", "emesso_il", "valido_fino", "nome", "estensione", "dimensione", "nota", "stato", "motivo", "chi", "quando")}
    d["collegato"] = r["id"] in collegati
    return d


def documenti_fornitore(piva):
    with BLOCCO, _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM documenti WHERE piva = ? AND stato <> 'eliminato' ORDER BY quando DESC, id DESC", (piva,))]


def collegamenti(piva=None):
    """{fattura_id: {doc_id}} (tutti, o solo quelli dei documenti del fornitore)."""
    with BLOCCO, _conn() as c:
        q = "SELECT l.fattura_id, l.doc_id FROM doc_fatture l"
        args = ()
        if piva:
            q += " JOIN documenti d ON d.id = l.doc_id WHERE d.piva = ?"
            args = (piva,)
        out = {}
        for r in c.execute(q, args):
            out.setdefault(r["fattura_id"], set()).add(r["doc_id"])
        return out


def tutti_documenti():
    with BLOCCO, _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM documenti WHERE stato <> 'eliminato'")]


def carica(f, tipo, nome, contenuto, periodo, emesso_il, valido_fino, nota, chi, post, collega=True):
    """Archivia un documento del fornitore della fattura `f`; di default lo collega a questa fattura."""
    if tipo not in TIPI:
        raise ValueError("tipo di documento non valido")
    piva = f.get("fornitore_piva") or ""
    if not piva:
        raise ValueError("il fornitore non ha la partita IVA in Mago: non si può archiviare")
    if not contenuto or len(contenuto) > MAX_BYTE:
        raise ValueError("file vuoto o più grande di 25 MB")
    ext = Path(nome).suffix.lower()
    if ext not in ESTENSIONI:
        raise ValueError("formato non ammesso (PDF, immagini, ZIP, P7M, XLSX, CSV, TXT)")
    t = TIPI[tipo]
    if t["periodicita"] == "mensile":
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", periodo or ""):
            raise ValueError("indicare il mese di riferimento")
        emesso_il, valido_fino = (emesso_il or None), None
    else:
        periodo = None
        try:
            if emesso_il:
                date.fromisoformat(emesso_il)
            if valido_fino:
                date.fromisoformat(valido_fino)
        except ValueError:
            raise ValueError("data non valida") from None
        if not valido_fino and emesso_il:
            valido_fino = scadenza_calcolata(tipo, emesso_il)
        if not valido_fino:
            raise ValueError("indicare la data di emissione o quella di scadenza")
    sicuro = re.sub(r"[^\w.\- ]", "_", Path(nome).stem)[:80] or "documento"
    sha = hashlib.sha256(contenuto).hexdigest()
    with BLOCCO, _conn() as c:
        dup = c.execute("SELECT id FROM documenti WHERE piva = ? AND tipo = ? AND sha256 = ? AND stato <> 'eliminato'", (piva, tipo, sha)).fetchone()
        if dup:
            if collega:
                c.execute("INSERT OR IGNORE INTO doc_fatture VALUES (?,?,?,?)", (f["id"], dup["id"], chi, _ora()))
            raise ValueError(f"questo file è già archiviato (documento n. {dup['id']}): l'ho collegato alla fattura" if collega else "file già archiviato")
        cur = c.execute("INSERT INTO documenti (piva, fornitore, tipo, periodo, emesso_il, valido_fino, nome, estensione, dimensione, file, sha256, nota, chi, postazione, quando) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (piva, f.get("fornitore"), tipo, periodo, emesso_il, valido_fino, Path(nome).name[:150], ext, len(contenuto), "", sha,
                         (nota or "")[:500], chi, post, _ora()))
        did = cur.lastrowid
        cartella = _cartella() / piva
        cartella.mkdir(parents=True, exist_ok=True)
        rel = f"{piva}/{did}_{sicuro}{ext}"
        (_cartella() / rel).write_bytes(contenuto)
        c.execute("UPDATE documenti SET file = ? WHERE id = ?", (rel, did))
        if collega:
            c.execute("INSERT OR IGNORE INTO doc_fatture VALUES (?,?,?,?)", (f["id"], did, chi, _ora()))
        _log(c, chi, post, "carica", piva=piva, fattura=f["id"], doc=did, dettaglio=f"{tipo} {Path(nome).name}")
    return did


def contenuto(doc_id):
    with BLOCCO, _conn() as c:
        r = c.execute("SELECT * FROM documenti WHERE id = ? AND stato <> 'eliminato'", (doc_id,)).fetchone()
    if not r:
        return None
    f = (_cartella() / r["file"]).resolve()
    if _cartella().resolve() not in f.parents or not f.is_file():
        return None
    return dict(nome=r["nome"], estensione=r["estensione"], contenuto=f.read_bytes(), piva=r["piva"])


def collega(fattura, doc_id, si, chi, post):
    with BLOCCO, _conn() as c:
        d = c.execute("SELECT piva FROM documenti WHERE id = ? AND stato <> 'eliminato'", (doc_id,)).fetchone()
        if not d or d["piva"] != fattura.get("fornitore_piva"):
            raise ValueError("documento non trovato o di un altro fornitore")
        if si:
            c.execute("INSERT OR IGNORE INTO doc_fatture VALUES (?,?,?,?)", (fattura["id"], doc_id, chi, _ora()))
        else:
            c.execute("DELETE FROM doc_fatture WHERE fattura_id = ? AND doc_id = ?", (fattura["id"], doc_id))
        _log(c, chi, post, "collega" if si else "scollega", piva=d["piva"], fattura=fattura["id"], doc=doc_id)


def imposta_stato(doc_id, stato, motivo, chi, post):
    """valido / non_valido (con motivo) / eliminato (errore di caricamento: sparisce, resta nel registro)."""
    if stato not in ("valido", "non_valido", "eliminato"):
        raise ValueError("stato non valido")
    motivo = (motivo or "").strip()[:300]
    if stato in ("non_valido", "eliminato") and not motivo:
        raise ValueError("serve il motivo")
    with BLOCCO, _conn() as c:
        r = c.execute("SELECT piva FROM documenti WHERE id = ?", (doc_id,)).fetchone()
        if not r:
            raise ValueError("documento non trovato")
        c.execute("UPDATE documenti SET stato = ?, motivo = ? WHERE id = ?", (stato, motivo if stato != "valido" else "", doc_id))
        _log(c, chi, post, "stato:" + stato, piva=r["piva"], doc=doc_id, dettaglio=motivo)


def registro(piva=None, fattura=None, n=100):
    with BLOCCO, _conn() as c:
        q, a = "SELECT * FROM registro", []
        cond = []
        if piva:
            cond.append("piva = ?"); a.append(piva)
        if fattura:
            cond.append("fattura_id = ?"); a.append(fattura)
        if cond:
            q += " WHERE " + " AND ".join(cond)
        return [dict(r) for r in c.execute(q + " ORDER BY id DESC LIMIT ?", (*a, n))]


# ---- valutazione e semaforo ----------------------------------------------------------------------
def valuta(f, stato_capo, reg, docs, coll, oggi=None, qte=None):
    """-> None se la fattura non è soggetta; altrimenti dict(semaforo, motivi, tipi[...]).
    `docs`: documenti del fornitore; `coll`: {doc_id} collegati a questa fattura; `qte`: {tipo: info} letta da Quartaevo per questo fornitore; `stato_capo`: stato complessivo di DEC.stato."""
    if not soggetta(f, reg):
        return None
    oggi = oggi or date.today().isoformat()
    piva = f["fornitore_piva"]
    mese = (f.get("data") or "")[:7]
    tipi, motivi, rosso, arancio = [], [], False, False
    for t in richiesti(piva, reg):
        mio = [d for d in docs if d["tipo"] == t["id"]]
        if t["periodicita"] == "mensile":
            cand = [d for d in mio if d["id"] in coll]
            buoni = [d for d in cand if d["stato"] == "valido"]
            if buoni:
                st, nota = "ok", "collegato"
            elif cand:
                st, nota = "non_valido", "segnato non valido: " + (cand[0].get("motivo") or "")
            else:
                st, nota = "manca", "da collegare" + (f" (mese {mese})" if mese else "")
            disponibili = [d["id"] for d in mio if d["id"] not in coll and d["stato"] == "valido" and d["periodo"] == mese]
        else:
            buoni = [d for d in mio if d["stato"] == "valido" and (d["valido_fino"] or "") >= oggi]
            q = (qte or {}).get(t["id"])
            if buoni:
                st, nota = "ok", "valido fino al " + max(d["valido_fino"] for d in buoni)
            elif q and q["ok"] and (q["valido_fino"] is None or q["valido_fino"] >= oggi):
                st, nota = "ok", "da Quartaevo, " + (f"valido fino al {q['valido_fino']}" if q["valido_fino"] else "scadenza non indicata")
            elif q and not q["ok"] and not mio:
                st, nota = "non_valido", "da Quartaevo: requisito non conforme"
            elif q and q["ok"] and not mio:
                st, nota = "scaduto", f"da Quartaevo: scaduto il {q['valido_fino']}"
            elif any(d["stato"] == "non_valido" for d in mio) and not any(d["stato"] == "valido" for d in mio):
                st, nota = "non_valido", "segnato non valido"
            elif mio:
                st, nota = "scaduto", "scaduto il " + max((d["valido_fino"] or "") for d in mio)
            else:
                st, nota = "manca", "non presente"
            disponibili = []
        if st in ("scaduto", "non_valido"):
            rosso = True
            motivi.append(f"{t['nome']}: {nota}")
        elif st == "manca":
            arancio = True
            motivi.append(f"{t['nome']}: {nota}")
        tipi.append(dict(id=t["id"], nome=t["nome"], descrizione=t["descrizione"], periodicita=t["periodicita"], stato=st, nota=nota,
                         quartaevo=(qte or {}).get(t["id"]),
                         documenti=[d["id"] for d in (buoni if st == "ok" else mio)], disponibili=disponibili))
    if stato_capo in ("da_bloccare", "bloccata_in_mago"):
        rosso = True
        motivi.append("non autorizzata dal capo commessa")
    elif stato_capo not in ("autorizzata", "sotto_soglia", "risolta"):
        arancio = True
        motivi.append("manca la conferma del capo commessa" if stato_capo == "da_valutare" else "conferma del capo commessa solo parziale")
    semaforo = "rosso" if rosso else "arancione" if arancio else "verde"
    return dict(semaforo=semaforo, motivi=motivi, tipi=tipi)


def valuta_tutte(fatture, stati, oggi=None, quartaevo=None):
    """{fattura_id: valutazione} per le fatture soggette; `stati` = {fattura_id: stato}; `quartaevo` = {piva: {tipo: info}}."""
    reg, docs_all, coll = regimi(), tutti_documenti(), collegamenti()
    per_piva = {}
    for d in docs_all:
        per_piva.setdefault(d["piva"], []).append(d)
    out = {}
    for f in fatture:
        v = valuta(f, stati.get(f["id"], "da_valutare"), reg, per_piva.get(f.get("fornitore_piva"), []), coll.get(f["id"], set()), oggi,
                   (quartaevo or {}).get(f.get("fornitore_piva")))
        if v is not None:
            out[f["id"]] = v
    return out


def avvisi_scadenza(fatture, oggi=None):
    """Documenti a scadenza dei fornitori con fatture aperte soggette al controllo che stanno per scadere (entro `avvisi_giorni_prima`)
    o sono scaduti, senza un documento valido più recente dello stesso tipo. Ogni documento è segnalato una volta per tipo di avviso
    («in scadenza», «scaduto»). -> [(fornitore, tipo, valido_fino, giorni, n_fatture, importo)] da spedire all'Amministrazione."""
    oggi_d = date.fromisoformat(oggi) if oggi else date.today()
    reg = regimi()
    per_piva = {}
    for f in fatture:
        if soggetta(f, reg):
            p = per_piva.setdefault(f["fornitore_piva"], dict(nome=f["fornitore"], n=0, importo=0.0))
            p["n"] += 1
            p["importo"] += f.get("da_pagare") or 0.0
    out = []
    docs = tutti_documenti()
    with BLOCCO, _conn() as c:
        for piva, p in per_piva.items():
            for t in richiesti(piva, reg):
                if t["periodicita"] != "scadenza":
                    continue
                mie = [d for d in docs if d["piva"] == piva and d["tipo"] == t["id"] and d["stato"] == "valido" and d["valido_fino"]]
                if not mie:
                    continue
                ultimo = max(mie, key=lambda d: d["valido_fino"])           # il più lungo: se anche questo scade, serve il rinnovo
                giorni = (date.fromisoformat(ultimo["valido_fino"]) - oggi_d).days
                if giorni > CFG["avvisi_giorni_prima"]:
                    continue
                genere = "scaduto" if giorni < 0 else "in_scadenza"
                if c.execute("SELECT 1 FROM avvisi WHERE doc_id = ? AND tipo = ?", (ultimo["id"], genere)).fetchone():
                    continue
                c.execute("INSERT INTO avvisi VALUES (?,?,?)", (ultimo["id"], genere, _ora()))
                out.append((p["nome"], t["nome"], ultimo["valido_fino"], giorni, p["n"], p["importo"]))
    return sorted(out, key=lambda r: r[3])
