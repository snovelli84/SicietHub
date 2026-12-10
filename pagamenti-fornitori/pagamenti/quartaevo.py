"""Documenti dei fornitori già presenti in Quartaevo (qualità/sicurezza), letti in SOLA LETTURA.

Quartaevo tiene, per ogni fornitore qualificato, i requisiti (DURC, DURF, CCIAA, polizza RCT/RCO…) con la scadenza del documento caricato
(`MYQBT_SUPQLFDET_REQUIS.DT_DOC_EXP`). Qui si legge solo lo stato e la scadenza (mai il contenuto) e li si offre a Pagamenti come fonte dei
documenti a scadenza, così non vanno caricati due volte. La lettura avviene a ogni estrazione di Mago e finisce in data/quartaevo.json.
Chiave verso Mago: partita IVA. Il permesso SQL è limitato per colonna (icem/quartaevo-fornitori-sola-lettura.sql)."""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
COMMESSE = RADICE.parent / "dashboard-commesse"
CFG = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))["subappalto"]["quartaevo"]
SERVER, DATABASE, PORTACHIAVI = "192.168.1.156,1433", "Q3", "quartaevo-sql"


def piva_pulita(v):
    s = re.sub(r"\W", "", str(v or "")).upper()
    return s[2:] if len(s) == 13 and s.startswith("IT") else s


def _data(x):
    s = x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else str(x or "")[:10]
    return None if s < "1900-01-01" else s


SQL = ("SELECT s.TXT_VAT, r.KEY_QUESTION, r.FLG_OK, r.FLG_NOTOK, r.FLG_NOTAP, r.DT_DOC_EXP, r.DOC_DOCUMENTAL, q.COD_RIFERIMENTO "
       "FROM dbo.MYQBT_SUPQLFDET_REQUIS r JOIN dbo.MYQBT_SUPQLF q ON q.COD_RIFERIMENTO = r.COD_RIFERIMENTO "
       "JOIN dbo.MYQBT_SUPLR s ON s.COD_RIFERIMENTO = q.KEY_REFERENCE "
       "WHERE r.TEST_ = '0' AND q.TEST_ = '0' AND s.TEST_ = '0' AND s.TXT_VAT IS NOT NULL AND r.KEY_QUESTION IN (" +
       ",".join("'%s'" % v for v in CFG.values()) + ")")


def interpreta(righe):
    """-> {piva: {tipo: dict(valido_fino, ok, documento, qualifica)}}. Per ogni fornitore/tipo vale il requisito con la scadenza più lontana."""
    per_domanda = {v: k for k, v in CFG.items()}
    out = {}
    for vat, domanda, ok, notok, notap, scad, doc, qualifica in righe:
        tipo = per_domanda.get(str(domanda).strip())
        piva = piva_pulita(vat)
        if not tipo or not piva or str(notap).strip() == "1":
            continue
        presente = str(ok).strip() == "1" and str(notok).strip() != "1" and doc is not None and int(doc) > 0
        fino = _data(scad)
        if fino and fino >= "2099-01-01":
            fino = None                                             # «senza scadenza»
        nuovo = dict(valido_fino=fino, ok=presente, documento=int(doc) if doc is not None and int(doc) > 0 else None, qualifica=str(qualifica))
        prec = out.setdefault(piva, {}).get(tipo)
        if not prec or (nuovo["ok"], nuovo["valido_fino"] or "9999") > (prec["ok"], prec["valido_fino"] or "9999"):
            out.setdefault(piva, {})[tipo] = nuovo
    return out


def leggi():
    if str(COMMESSE / "pipeline") not in sys.path:
        sys.path.append(str(COMMESSE / "pipeline"))
    import sorgente_sql
    cfg = dict(json.loads((COMMESSE / "config/soglie.json").read_text(encoding="utf-8"))["sql"])
    locale = COMMESSE / "config/sql.json"
    if locale.exists():
        cfg.update(json.loads(locale.read_text(encoding="utf-8")))
    cfg.update(server=SERVER, database=DATABASE, utente="siciet_dashboard", keychain_servizio=PORTACHIAVI, password_env="QUARTAEVO_SQL_PASSWORD")
    conn = sorgente_sql.connetti(cfg)
    try:
        c = conn.cursor()
        c.execute(SQL)
        return interpreta(c.fetchall())
    finally:
        conn.close()


def aggiorna(percorso):
    """Rilegge Quartaevo e salva; se non risponde lascia il file precedente (con la data dell'ultima lettura buona)."""
    d = dict(letto_il=datetime.now().isoformat(timespec="seconds"), fornitori=leggi())
    tmp = percorso.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(percorso)
    return d


def carica(percorso):
    try:
        return json.loads(percorso.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return dict(letto_il=None, fornitori={})
