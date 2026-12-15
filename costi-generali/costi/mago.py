"""Lettura da Mago (SOLA LETTURA, in tempo reale) dei costi generali: conti `06…` con la nota GENERALE nel piano dei conti.
Anno = anno della data di registrazione; le scritture di chiusura dei conti economici (causale BCE) sono escluse."""
import json
import sys
import threading
import time
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
COMMESSE = RADICE.parent / "dashboard-commesse"
CFG = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(COMMESSE))
from pipeline import sorgente_sql  # noqa: E402

CONTI = ("SELECT Account, Description, Notes, Disabled FROM MA_ChartOfAccounts WHERE Account LIKE '06%'")
SALDI = ("SELECT d.Account, YEAR(d.PostingDate), MONTH(d.PostingDate), "
         "SUM(CASE WHEN d.DebitCreditSign = ? THEN d.Amount ELSE -d.Amount END), "
         "SUM(CASE WHEN MONTH(d.PostingDate) * 100 + DAY(d.PostingDate) <= ? THEN (CASE WHEN d.DebitCreditSign = ? THEN d.Amount ELSE -d.Amount END) ELSE 0 END), "
         "SUM(CASE WHEN MONTH(d.PostingDate) * 100 + DAY(d.PostingDate) BETWEEN ? AND ? THEN (CASE WHEN d.DebitCreditSign = ? THEN d.Amount ELSE -d.Amount END) ELSE 0 END) "
         "FROM MA_JournalEntriesGLDetail d JOIN MA_JournalEntries j ON j.JournalEntryId = d.JournalEntryId "
         "JOIN MA_ChartOfAccounts c ON c.Account = d.Account "
         "WHERE d.Account LIKE '06%' AND LEN(RTRIM(d.Account)) = 8 AND UPPER(LTRIM(RTRIM(c.Notes))) LIKE ? AND j.AccTpl <> ? "
         "GROUP BY d.Account, YEAR(d.PostingDate), MONTH(d.PostingDate)")
CHIUSI = "SELECT DISTINCT YEAR(PostingDate) FROM MA_JournalEntries WHERE AccTpl = ?"
MOVIMENTI = ("SELECT TOP (3000) j.PostingDate, j.DocumentDate, j.DocNo, j.RefNo, j.AccTpl, d.CustSupp, s.CompanyName, d.Notes, "
             "CASE WHEN d.DebitCreditSign = ? THEN d.Amount ELSE -d.Amount END "
             "FROM MA_JournalEntriesGLDetail d JOIN MA_JournalEntries j ON j.JournalEntryId = d.JournalEntryId "
             "LEFT JOIN MA_CustSupp s ON s.CustSuppType = d.CustSuppType AND s.CustSupp = d.CustSupp AND d.CustSupp <> '' "
             "WHERE d.Account = ? AND YEAR(j.PostingDate) = ? AND j.AccTpl <> ? ORDER BY j.PostingDate, d.JournalEntryId, d.Line")
_blocco = threading.Lock()
_cache = {"quando": 0.0, "dati": None}


def connetti():
    sql = dict(json.loads((COMMESSE / "config/soglie.json").read_text(encoding="utf-8"))["sql"])
    loc = COMMESSE / "config/sql.json"
    if loc.exists():
        sql.update(json.loads(loc.read_text(encoding="utf-8")))
    return sorgente_sql.connetti(sql)


def _s(x):
    return (x or "").strip() if isinstance(x, str) else ("" if x is None else str(x))


def leggi(oggi_mmgg, dal=101, al=1231):
    """-> dict(conti={conto: (descrizione, disabilitato, nota)}, classi={codice4: descrizione}, saldi=[(conto, anno, mese, intero, fino_a_oggi, nel_periodo)], chiusi=[anni])
    `nel_periodo` = solo i giorni tra dal e al (formato MMGG, uguali per ogni anno)."""
    dare, bce = CFG["segno_dare"], CFG["causale_chiusura"]
    conn = connetti()
    try:
        c = conn.cursor()
        c.execute(CONTI)
        piano = [(_s(a), _s(d), _s(n), _s(x) in ('1', 'True', 'true')) for a, d, n, x in c.fetchall()]  # «Disabled» è un carattere '0'/'1'
        c.execute(SALDI, (dare, oggi_mmgg, dare, dal, al, dare, CFG["nota_conti"] + "%", bce))
        saldi = [(_s(a), int(y), int(m), float(t or 0), float(p or 0), float(q or 0)) for a, y, m, t, p, q in c.fetchall()]
        c.execute(CHIUSI, (bce,))
        chiusi = sorted(int(r[0]) for r in c.fetchall())
    finally:
        conn.close()
    conti = {a: (d, dis, n) for a, d, n, dis in piano if len(a) == 8 and n.upper().startswith(CFG["nota_conti"])}
    classi = {a: d for a, d, n, dis in piano if len(a) == 4}
    return dict(conti=conti, classi=classi, saldi=saldi, chiusi=chiusi)


def letto(oggi, forza=False, dal=101, al=1231):
    """Come leggi(), con 30 secondi di memoria per non rileggere tutto a ogni clic; `forza` rilegge subito."""
    with _blocco:
        if not forza and _cache["dati"] and time.time() - _cache["quando"] < CFG["cache_secondi"] and _cache["chiave"] == (oggi, dal, al):
            return _cache["dati"], _cache["quando"]
        d = leggi(oggi.month * 100 + oggi.day, dal, al)
        _cache.update(dati=d, quando=time.time(), chiave=(oggi, dal, al))
        return d, _cache["quando"]


def movimenti(conto, anno):
    conn = connetti()
    try:
        c = conn.cursor()
        c.execute(MOVIMENTI, (CFG["segno_dare"], conto, int(anno), CFG["causale_chiusura"]))
        out = []
        for pd, dd, doc, ref, tpl, cs, nome, note, imp in c.fetchall():
            out.append(dict(data=str(pd)[:10], data_doc=str(dd)[:10] if dd else "", documento=_s(doc), registrazione=_s(ref), causale=_s(tpl),
                            fornitore=_s(nome) or _s(cs), note=_s(note), importo=round(float(imp or 0), 2)))
        return out
    finally:
        conn.close()
