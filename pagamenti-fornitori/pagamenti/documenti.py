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
CREATE TABLE IF NOT EXISTS sblocchi_incasso (fattura_id INTEGER PRIMARY KEY, motivo TEXT NOT NULL, chi TEXT NOT NULL, postazione TEXT, quando TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS avvisi (doc_id INTEGER NOT NULL, tipo TEXT NOT NULL, quando TEXT NOT NULL, PRIMARY KEY (doc_id, tipo));
CREATE TABLE IF NOT EXISTS registro (id INTEGER PRIMARY KEY, quando TEXT NOT NULL, chi TEXT NOT NULL, postazione TEXT, azione TEXT NOT NULL,
  piva TEXT, fattura_id INTEGER, doc_id INTEGER, dettaglio TEXT);
CREATE TABLE IF NOT EXISTS personale (id INTEGER PRIMARY KEY, fattura_id INTEGER NOT NULL, commessa TEXT NOT NULL, nome TEXT NOT NULL,
  chi TEXT NOT NULL, quando TEXT NOT NULL, UNIQUE (fattura_id, commessa, nome));
"""


def _conn():
    db = aziende.percorso(DB)
    db.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(db, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    colonne = {r[1] for r in c.execute("PRAGMA table_info(regime)")}
    for nome in ("fornitore", "incasso_cliente", "incasso_nota"):
        if nome not in colonne:
            c.execute(f"ALTER TABLE regime ADD COLUMN {nome} TEXT")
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


def imposta_regime(piva, soggetto, extra, nota, chi, post, nome=None):
    piva = re.sub(r"\W", "", piva or "").upper()
    if not piva:
        raise ValueError("partita IVA mancante")
    extra = [e for e in (extra or []) if e in TIPI]
    if soggetto not in (None, True, False):
        raise ValueError("valore non valido")
    with BLOCCO, _conn() as c:
        c.execute("INSERT INTO regime (piva, soggetto, extra, nota, chi, quando, fornitore) VALUES (?,?,?,?,?,?,?) ON CONFLICT(piva) DO UPDATE SET "
                  "soggetto=excluded.soggetto, extra=excluded.extra, nota=excluded.nota, chi=excluded.chi, quando=excluded.quando, "
                  "fornitore=COALESCE(excluded.fornitore, regime.fornitore)",
                  (piva, None if soggetto is None else int(soggetto), json.dumps(extra), (nota or "")[:300], chi, _ora(), (nome or "")[:120] or None))
        _log(c, chi, post, "regime", piva=piva, dettaglio=json.dumps(dict(soggetto=soggetto, extra=extra, nota=(nota or "")[:300]), ensure_ascii=False))


def imposta_incasso(piva, cliente, nota, chi, post, nome=None):
    """Condizione «si paga solo dopo l'incasso dal cliente» per un fornitore (subappaltatore). `cliente` = parola del nome del cliente (es. «RAI»); vuoto = nessuna condizione."""
    piva = re.sub(r"\W", "", piva or "").upper()
    if not piva:
        raise ValueError("partita IVA mancante")
    cliente = (cliente or "").strip()[:80]
    with BLOCCO, _conn() as c:
        c.execute("INSERT INTO regime (piva, soggetto, extra, nota, chi, quando, fornitore, incasso_cliente, incasso_nota) VALUES (?,NULL,'[]','',?,?,?,?,?) "
                  "ON CONFLICT(piva) DO UPDATE SET incasso_cliente=excluded.incasso_cliente, incasso_nota=excluded.incasso_nota, chi=excluded.chi, quando=excluded.quando, "
                  "fornitore=COALESCE(excluded.fornitore, regime.fornitore)",
                  (piva, chi, _ora(), (nome or "")[:120] or None, cliente or None, (nota or "")[:300] or None))
        _log(c, chi, post, "condizione incasso", piva=piva, dettaglio=json.dumps(dict(cliente=cliente, nota=(nota or "")[:300]), ensure_ascii=False))


def sblocchi_incasso():
    with BLOCCO, _conn() as c:
        return {r["fattura_id"]: dict(r) for r in c.execute("SELECT * FROM sblocchi_incasso")}


def sblocca_incasso(fattura_id, si, motivo, chi, post):
    """Sblocco manuale (Amministrazione/Direzione) di una fattura in attesa dell'incasso del cliente; il motivo è obbligatorio."""
    with BLOCCO, _conn() as c:
        if si:
            if not (motivo or "").strip():
                raise ValueError("motivo obbligatorio")
            c.execute("INSERT OR REPLACE INTO sblocchi_incasso (fattura_id, motivo, chi, postazione, quando) VALUES (?,?,?,?,?)", (fattura_id, motivo.strip()[:300], chi, post, _ora()))
        else:
            c.execute("DELETE FROM sblocchi_incasso WHERE fattura_id=?", (fattura_id,))
        _log(c, chi, post, "sblocco incasso" if si else "ripristino blocco incasso", fattura=fattura_id, dettaglio=(motivo or "")[:300])


def _parola(testo, parola):
    return bool(re.search(r"(?<![A-Z0-9])" + re.escape(parola.upper().strip()) + r"(?![A-Z0-9])", (testo or "").upper()))


def condizione_incasso(f, reg, clienti, sbl, tolleranza=1.0):
    """None se per questo fornitore non c'è la condizione; altrimenti dict(attiva, soddisfatta, sbloccata, cliente, commesse[...], da_incassare, nota).
    Regola (Simone, 16/12/2026): per ogni commessa intestata a quel cliente conta SOLO L'ULTIMA FATTURA emessa al cliente (per data): la condizione è
    soddisfatta quando quella fattura è incassata. Le note di credito non contano. `clienti` = {commessa: dict(cliente, fatture[...])} (cassa.carica_clienti)."""
    r = reg.get(f.get("fornitore_piva") or "") or {}
    parola = (r.get("incasso_cliente") or "").strip()
    if not parola:
        return None
    comm, tot, senza = [], 0.0, False
    for q in f.get("commesse") or []:
        info = clienti.get(q["commessa"])
        if not info or not _parola(info["cliente"], parola):
            continue
        fatt = [x for x in info["fatture"] if (x.get("tipo") or "Fattura").lower().startswith("fattura")]
        ultima = max(fatt, key=lambda x: (x.get("data") or "", str(x.get("nr") or ""))) if fatt else None
        if ultima is None:
            senza = True
            comm.append(dict(commessa=q["commessa"], cliente=info["cliente"], da_incassare=0.0, ultima=None, fatture_aperte=[]))
            continue
        res = round(ultima.get("residuo") or 0, 2)
        aperta = res > tolleranza
        tot += res if aperta else 0.0
        comm.append(dict(commessa=q["commessa"], cliente=info["cliente"], da_incassare=res if aperta else 0.0,
                         ultima=dict(nr=ultima.get("nr"), data=ultima.get("data"), residuo=res, scadenza=ultima.get("scadenza"), giorni_ritardo=ultima.get("giorni_ritardo"), saldata=not aperta),
                         fatture_aperte=[dict(nr=ultima.get("nr"), data=ultima.get("data"), residuo=res, giorni_ritardo=ultima.get("giorni_ritardo"))] if aperta else []))
    if not comm:
        return dict(attiva=False, soddisfatta=True, sbloccata=False, cliente=parola, commesse=[], da_incassare=0.0, nota=r.get("incasso_nota") or "")
    sb = sbl.get(f["id"])
    soddisfatta = tot <= tolleranza and not senza
    return dict(attiva=True, soddisfatta=soddisfatta, sbloccata=bool(sb) and not soddisfatta, sblocco=sb, cliente=parola, commesse=comm,
                da_incassare=round(tot, 2), nessuna_fattura=senza, nota=r.get("incasso_nota") or "")


def incasso_fatture(fatture):
    """{fattura_id: condizione} per le fatture soggette (reverse charge) con condizione attiva e non soddisfatta o sbloccata: serve anche ai capi commessa."""
    reg = regimi()
    if not any((r.get("incasso_cliente") or "").strip() for r in reg.values()):
        return {}
    from pagamenti import cassa
    clienti, sbl, out = cassa.carica_clienti(), sblocchi_incasso(), {}
    for f in fatture:
        if not soggetta(f, reg):
            continue
        c = condizione_incasso(f, reg, clienti, sbl)
        if c and c["attiva"] and not c["soddisfatta"]:
            out[f["id"]] = c
    return out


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
            if collega and f.get("id"):
                c.execute("INSERT OR IGNORE INTO doc_fatture VALUES (?,?,?,?)", (f["id"], dup["id"], chi, _ora()))
            raise ValueError(f"questo file è già archiviato (documento n. {dup['id']}): l'ho collegato alla fattura" if collega and f.get("id") else "file già archiviato")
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
        if collega and f.get("id"):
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


def personale(fattura_id):
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT id, commessa, nome, chi, quando FROM personale WHERE fattura_id = ? ORDER BY commessa, nome", (fattura_id,))]


def personale_aggiungi(fattura, commessa, nomi, chi, post):
    """Nominativi dei dipendenti del subappaltatore collegati alla fattura, per commessa (solo i nomi)."""
    nomi = [" ".join(str(n).split()).upper()[:80] for n in nomi if str(n).strip()]
    commessa = str(commessa or "").strip()[:30]
    if not nomi or not commessa:
        raise ValueError("servono commessa e almeno un nominativo")
    with BLOCCO, _conn() as c:
        for n in nomi:
            c.execute("INSERT OR IGNORE INTO personale (fattura_id, commessa, nome, chi, quando) VALUES (?,?,?,?,?)", (fattura["id"], commessa, n, chi, _ora()))
        _log(c, chi, post, "personale+", piva=fattura.get("fornitore_piva"), fattura=fattura["id"], dettaglio=f"{commessa}: " + ", ".join(nomi))


def personale_togli(fattura, pid, chi, post):
    with BLOCCO, _conn() as c:
        r = c.execute("SELECT commessa, nome FROM personale WHERE id = ? AND fattura_id = ?", (pid, fattura["id"])).fetchone()
        if not r:
            raise ValueError("nominativo non trovato")
        c.execute("DELETE FROM personale WHERE id = ?", (pid,))
        _log(c, chi, post, "personale-", piva=fattura.get("fornitore_piva"), fattura=fattura["id"], dettaglio=f"{r['commessa']}: {r['nome']}")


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
def _stato_scadenza(mio, q, oggi):
    """Stato attuale di un documento a scadenza: documenti caricati (`mio`) e, in mancanza, quello letto da Quartaevo (`q`)."""
    buoni = [d for d in mio if d["stato"] == "valido" and (d["valido_fino"] or "") >= oggi]
    if buoni:
        return "ok", "valido fino al " + max(d["valido_fino"] for d in buoni)
    if q and q["ok"] and (q["valido_fino"] is None or q["valido_fino"] >= oggi):
        return "ok", "da Quartaevo, " + (f"valido fino al {q['valido_fino']}" if q["valido_fino"] else "scadenza non indicata")
    if q and not q["ok"] and not mio:
        return "non_valido", "da Quartaevo: requisito non conforme"
    if q and q["ok"] and not mio:
        return "scaduto", f"da Quartaevo: scaduto il {q['valido_fino']}"
    if any(d["stato"] == "non_valido" for d in mio) and not any(d["stato"] == "valido" for d in mio):
        return "non_valido", "segnato non valido"
    if mio:
        return "scaduto", "scaduto il " + max((d["valido_fino"] or "") for d in mio)
    return "manca", "non presente"


def valuta(f, stato_capo, reg, docs, coll, oggi=None, qte=None, incasso=None):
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
            st, nota = _stato_scadenza(mio, (qte or {}).get(t["id"]), oggi)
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
    if incasso and incasso["attiva"] and not incasso["soddisfatta"] and not incasso["sbloccata"]:
        rosso = True
        motivi.append((f"da pagare solo dopo l'incasso dell'ultima fattura al cliente ({incasso['cliente']}): ancora {incasso['da_incassare']:,.2f} € da incassare" if not incasso.get("nessuna_fattura")
                       else f"da pagare solo dopo l'incasso dal cliente ({incasso['cliente']}): nessuna fattura emessa al cliente").replace(",", "X").replace(".", ",").replace("X", "."))
    elif incasso and incasso["sbloccata"]:
        motivi.append(f"sbloccata a mano da {incasso['sblocco']['chi']} (incasso del cliente non ancora completo)")
    if stato_capo in ("da_bloccare", "bloccata_in_mago"):
        rosso = True
        motivi.append("non autorizzata dal capo commessa")
    elif stato_capo not in ("autorizzata", "sotto_soglia", "risolta"):
        arancio = True
        motivi.append("manca la conferma del capo commessa" if stato_capo == "da_valutare" else "conferma del capo commessa solo parziale")
    semaforo = "rosso" if rosso else "arancione" if arancio else "verde"
    return dict(semaforo=semaforo, motivi=motivi, tipi=tipi, incasso=incasso)


def valuta_tutte(fatture, stati, oggi=None, quartaevo=None):
    """{fattura_id: valutazione} per le fatture soggette; `stati` = {fattura_id: stato}; `quartaevo` = {piva: {tipo: info}}."""
    reg, docs_all, coll = regimi(), tutti_documenti(), collegamenti()
    sbl = sblocchi_incasso()
    from pagamenti import cassa
    clienti = cassa.carica_clienti() if any((r.get("incasso_cliente") or "").strip() for r in reg.values()) else {}
    per_piva = {}
    for d in docs_all:
        per_piva.setdefault(d["piva"], []).append(d)
    out = {}
    for f in fatture:
        v = valuta(f, stati.get(f["id"], "da_valutare"), reg, per_piva.get(f.get("fornitore_piva"), []), coll.get(f["id"], set()), oggi,
                   (quartaevo or {}).get(f.get("fornitore_piva")), condizione_incasso(f, reg, clienti, sbl))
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


# ---- vista per fornitore e storico ---------------------------------------------------------------
def _copertura(d):
    """(da, a) del periodo coperto da un documento a scadenza: emissione (o scadenza meno la durata) -> scadenza."""
    t, fine, inizio = TIPI[d["tipo"]], d["valido_fino"], d["emesso_il"]
    if not inizio and fine:
        if t.get("durata_giorni"):
            inizio = (date.fromisoformat(fine) - timedelta(days=t["durata_giorni"])).isoformat()
        elif t.get("durata_mesi"):
            inizio = aggiungi_mesi(date.fromisoformat(fine), -t["durata_mesi"]).isoformat()
    return inizio, fine


def _mesi(da, a):
    y, m = int(da[:4]), int(da[5:7])
    while f"{y:04d}-{m:02d}" <= a:
        yield f"{y:04d}-{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def scheda_fornitori(fatture, quartaevo=None, oggi=None, da_contratto=None):
    """Elenco dei fornitori soggetti al controllo (con fatture aperte soggette o documenti archiviati), con lo stato di ogni documento a scadenza."""
    oggi = oggi or date.today().isoformat()
    reg, per_piva = regimi(), {}
    for d in tutti_documenti():
        per_piva.setdefault(d["piva"], []).append(d)
    forn = {}
    for f in fatture:
        piva = f.get("fornitore_piva") or ""
        if piva and soggetta(f, reg):
            x = forn.setdefault(piva, dict(piva=piva, fornitore=f["fornitore"], n_fatture=0, aperto=0.0, prossima=None))
            x["n_fatture"] += 1
            x["aperto"] = round(x["aperto"] + (f.get("da_pagare") or 0), 2)
            if f.get("scadenza") and (x["prossima"] is None or f["scadenza"] < x["prossima"]):
                x["prossima"] = f["scadenza"]
    for piva, docs in per_piva.items():
        if piva not in forn and (reg.get(piva) or {}).get("soggetto") != 0:
            forn[piva] = dict(piva=piva, fornitore=docs[0]["fornitore"], n_fatture=0, aperto=0.0, prossima=None)
    for piva, c in (da_contratto or {}).items():         # con un contratto valido: compaiono anche senza fatture in reverse charge
        if (reg.get(piva) or {}).get("soggetto") == 0:
            continue
        if piva not in forn:
            forn[piva] = dict(piva=piva, fornitore=c["nome"], n_fatture=0, aperto=0.0, prossima=None)
    for piva, r in reg.items():                          # aggiunti a mano, anche senza fatture né documenti
        if r["soggetto"] == 1 and piva not in forn:
            forn[piva] = dict(piva=piva, fornitore=r.get("fornitore") or piva, n_fatture=0, aperto=0.0, prossima=None)
    out = []
    for piva, x in forn.items():
        x["manuale"] = (reg.get(piva) or {}).get("soggetto") == 1
        x["contratti"] = ((da_contratto or {}).get(piva) or {}).get("contratti", [])
        req = {t["id"] for t in richiesti(piva, reg)}
        docs, qte = per_piva.get(piva, []), (quartaevo or {}).get(piva) or {}
        tipi, rosso, arancio, scad = {}, False, False, []
        for t in CFG["tipi_documento"]:
            mio = [d for d in docs if d["tipo"] == t["id"]]
            if t["periodicita"] == "mensile":
                ps = sorted(d["periodo"] for d in mio if d["stato"] == "valido" and d["periodo"])
                tipi[t["id"]] = dict(richiesto=t["id"] in req, ultimo=ps[-1] if ps else None, n=len(ps))
                continue
            q = qte.get(t["id"])
            if not mio and not q:
                st, nota = ("manca", "non presente") if t["id"] in req else ("nr", "")
            else:
                st, nota = _stato_scadenza(mio, q, oggi)
            fine = max([d["valido_fino"] for d in mio if d["stato"] == "valido" and d["valido_fino"]] + ([q["valido_fino"]] if q and q["ok"] and q["valido_fino"] else []), default=None)
            tipi[t["id"]] = dict(richiesto=t["id"] in req, stato=st, nota=nota, valido_fino=fine, fonte="Quartaevo" if (q and not [d for d in mio if d["stato"] == "valido"]) else "caricato" if mio else None)
            if t["id"] in req:
                rosso |= st in ("scaduto", "non_valido")
                arancio |= st == "manca"
                if st == "ok" and fine:
                    scad.append(fine)
        prima = min(scad) if scad else None
        out.append(dict(x, tipi=tipi, semaforo="rosso" if rosso else "arancione" if arancio else "verde", prima_scadenza=prima,
                        giorni=(date.fromisoformat(prima) - date.fromisoformat(oggi)).days if prima else None))
    return sorted(out, key=lambda r: ({"rosso": 0, "arancione": 1, "verde": 2}[r["semaforo"]], r["giorni"] if r["giorni"] is not None else 99999, r["fornitore"] or ""))


def storico_fornitore(piva, quartaevo=None, oggi=None):
    """Scheda del fornitore: per ogni tipo, i documenti (tutti, anche i vecchi) con il periodo coperto, i buchi e lo stato attuale."""
    oggi = oggi or date.today().isoformat()
    reg = regimi()
    docs = documenti_fornitore(piva)
    qte = (quartaevo or {}).get(piva) or {}
    req = {t["id"] for t in richiesti(piva, reg)}
    tipi = []
    for t in CFG["tipi_documento"]:
        mio = [d for d in docs if d["tipo"] == t["id"]]
        q = qte.get(t["id"])
        mens = t["periodicita"] == "mensile"
        voci, buchi = [], []
        if mens:
            for d in sorted(mio, key=lambda d: (d["periodo"] or "", d["id"]), reverse=True):
                voci.append(dict({k: d[k] for k in ("id", "periodo", "nome", "stato", "motivo", "chi", "quando", "nota")}, ruolo="valido" if d["stato"] == "valido" else "non_valido"))
            ok = sorted({d["periodo"] for d in mio if d["stato"] == "valido" and d["periodo"]})
            if len(ok) > 1:
                buchi = [m for m in _mesi(ok[0], ok[-1]) if m not in ok]
            st, nota = ("ok", f"ultimo mese: {ok[-1]}") if ok else (("manca", "nessun documento") if t["id"] in req else ("nr", ""))
        else:
            attuale = max((d["valido_fino"] for d in mio if d["stato"] == "valido" and (d["valido_fino"] or "") >= oggi), default=None)
            cop = []
            for d in sorted(mio, key=lambda d: (d["valido_fino"] or "", d["id"]), reverse=True):
                da, a = _copertura(d)
                if d["stato"] == "non_valido":
                    ruolo = "non_valido"
                elif (d["valido_fino"] or "") < oggi:
                    ruolo = "scaduto"
                elif d["valido_fino"] == attuale:
                    ruolo = "attuale"
                else:
                    ruolo = "sostituito"
                voci.append(dict({k: d[k] for k in ("id", "nome", "emesso_il", "valido_fino", "stato", "motivo", "chi", "quando", "nota")}, da=da, a=a, ruolo=ruolo))
                if d["stato"] == "valido" and da and a:
                    cop.append((da, a))
            cop.sort()
            fine = None
            for da, a in cop:
                if fine and da > (date.fromisoformat(fine) + timedelta(days=1)).isoformat():
                    buchi.append(dict(da=(date.fromisoformat(fine) + timedelta(days=1)).isoformat(), a=(date.fromisoformat(da) - timedelta(days=1)).isoformat()))
                fine = max(fine or a, a)
            if not mio and not q:
                st, nota = ("manca", "non presente") if t["id"] in req else ("nr", "")
            else:
                st, nota = _stato_scadenza(mio, q, oggi)
        tipi.append(dict(id=t["id"], nome=t["nome"], descrizione=t["descrizione"], periodicita=t["periodicita"], richiesto=t["id"] in req,
                         stato=st, nota=nota, quartaevo=q, documenti=voci, buchi=buchi))
    nome = (docs[0]["fornitore"] if docs else None) or (reg.get(piva) or {}).get("fornitore")
    return dict(piva=piva, fornitore=nome, regime=reg.get(piva), tipi=tipi, registro=registro(piva=piva, n=200))
