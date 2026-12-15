"""Accesso a Mago4 in SOLA LETTURA per SICIET Pagamenti Fornitori.

- estrai(): fatture fornitori ancora da pagare (partite aperte) con documento di acquisto, commesse, capi, blocco,
  allegati disponibili -> data/fatture.json (ogni 30 minuti via launchd).
- dettaglio(id) e allegato(id): letti al momento della richiesta (righe della fattura, file PDF dall'archivio).
La connessione è quella di SICIET Commesse (stessa configurazione, password nel Portachiavi); stesso controllo «solo SELECT».
Il capo di una commessa viene dai dati di SICIET Commesse (dist/ia/commesse.json): fuori dal perimetro (spese generali,
commesse interne, in economia, di ex capi) la fattura spetta all'Amministrazione."""
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
COMMESSE = RADICE.parent / "dashboard-commesse"
sys.path.insert(0, str(COMMESSE))
from pipeline import sorgente_sql  # noqa: E402
from pagamenti import aziende  # noqa: E402

CFG = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))
M = CFG["mago"]
VISTA = M["vista_allegati"]
if not re.fullmatch(r"[A-Za-z0-9_]+\.dbo\.[A-Za-z0-9_]+", VISTA):
    raise RuntimeError("nome della vista degli allegati non valido")

Q = {
    "partite": ("SELECT p.PymtSchedId, p.CustSupp, p.DocNo, p.DocumentDate, p.TotalAmount, p.Blocked, p.CreditNote, "
                "d.InstallmentType, d.DebitCreditSign, d.InstallmentDate, d.AN_InstallmentDateFP, d.Amount, d.PaymentTerm, d.Blocked "
                "FROM MA_PyblsRcvbls p JOIN MA_PyblsRcvblsDetails d ON d.PymtSchedId = p.PymtSchedId "
                "WHERE p.CustSuppType = ? AND p.Settled = '0'"),
    "documenti": ("SELECT h.PymtSchedId, h.PurchaseDocId, h.DocumentType, h.DocNo, h.DocumentDate, h.Supplier, h.Job, "
                  "s.TaxableAmount, s.TotalAmount FROM MA_PurchaseDoc h "
                  "JOIN MA_PyblsRcvbls p ON p.PymtSchedId = h.PymtSchedId "
                  "LEFT JOIN MA_PurchaseDocSummary s ON s.PurchaseDocId = h.PurchaseDocId "
                  "WHERE h.PymtSchedId <> 0 AND p.Settled = '0' AND p.CustSuppType = ?"),
    "righe_commesse": ("SELECT r.PurchaseDocId, r.Job, SUM(r.TaxableAmount) FROM MA_PurchaseDocDetail r "
                       "JOIN MA_PurchaseDoc h ON h.PurchaseDocId = r.PurchaseDocId JOIN MA_PyblsRcvbls p ON p.PymtSchedId = h.PymtSchedId "
                       "WHERE p.Settled = '0' AND p.CustSuppType = ? GROUP BY r.PurchaseDocId, r.Job"),
    "ordini": ("SELECT DISTINCT r.PurchaseDocId, r.PurchaseOrdId, r.PurchaseOrdNo FROM MA_PurchaseDocDetail r "
               "JOIN MA_PurchaseDoc h ON h.PurchaseDocId = r.PurchaseDocId JOIN MA_PyblsRcvbls p ON p.PymtSchedId = h.PymtSchedId "
               "WHERE p.Settled = '0' AND p.CustSuppType = ? AND r.PurchaseOrdId IS NOT NULL AND r.PurchaseOrdId <> 0"),
    "fornitori": "SELECT CustSupp, CompanyName, TaxIdNumber FROM MA_CustSupp WHERE CustSuppType = ?",
    # documenti di acquisto con righe in reverse charge (subappalto): riconoscono i fornitori soggetti al controllo dei documenti
    "rc": ("SELECT DISTINCT h.PurchaseDocId FROM MA_PurchaseDoc h JOIN MA_PyblsRcvbls p ON p.PymtSchedId = h.PymtSchedId "
           "JOIN MA_PurchaseDocDetail d ON d.PurchaseDocId = h.PurchaseDocId "
           "WHERE p.Settled = '0' AND p.CustSuppType = ? AND (h.DocNo LIKE '%REV' OR h.DocNo LIKE '%REV[0-9]' OR d.TaxCode IN (" + ",".join("'%s'" % c for c in CFG["subappalto"]["codici_iva_reverse_charge"]) + "))"),
    "commesse": "SELECT Job, Description FROM MA_Jobs",
    "allegati": f"SELECT AttachmentID, PrimaryKeyValue, Name, ExtensionType, Size FROM {VISTA}",
    # al momento della richiesta
    "testata": ("SELECT h.PurchaseDocId, h.DocumentType, h.DocNo, h.DocumentDate, h.Supplier, h.Job, h.PymtSchedId, "
                "s.TaxableAmount, s.TaxAmount, s.TotalAmount FROM MA_PurchaseDoc h "
                "LEFT JOIN MA_PurchaseDocSummary s ON s.PurchaseDocId = h.PurchaseDocId WHERE h.PurchaseDocId = ?"),
    "righe": ("SELECT Line, LineType, Description, Item, UoM, Qty, UnitValue, DiscountFormula, TaxableAmount, TaxAmount, Job, "
              "PurchaseOrdNo, PurchaseOrdPos, BillOfLadingNo FROM MA_PurchaseDocDetail WHERE PurchaseDocId = ? ORDER BY Line"),
    "file": f"SELECT Name, ExtensionType, BinaryContent, PrimaryKeyValue FROM {VISTA} WHERE AttachmentID = ?",
}


def _d(x):
    if x is None:
        return None
    s = x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else str(x)[:10]
    return None if s < "1900-01-01" else s


def _f(x):
    return float(x) if x is not None else 0.0


def _s(x):
    return (x or "").strip() if isinstance(x, str) else ("" if x is None else str(x))


def connetti():
    cfg_c = json.loads((COMMESSE / "config/soglie.json").read_text(encoding="utf-8"))
    sql = dict(cfg_c["sql"])
    loc = COMMESSE / "config/sql.json"
    if loc.exists():
        sql.update(json.loads(loc.read_text(encoding="utf-8")))
    if aziende.corrente() != "siciet":
        sql["database"] = aziende.AZIENDE[aziende.corrente()]["db"]
    return sorgente_sql.connetti(sql)


def _sel(conn, nome, params=()):
    # stesso controllo «solo SELECT» della pipeline delle commesse; la vista degli allegati è quella dell'azienda
    chiave = "_pagamenti_" + aziende.corrente() + "_" + nome
    sorgente_sql.Q[chiave] = Q[nome].replace(VISTA, VISTA.replace("SICIET_DMS_M4", aziende.AZIENDE[aziende.corrente()]["dms"]))
    return sorgente_sql._select(conn, chiave, params)


def capi_commesse():
    """codice commessa (5 caratteri) -> capo, dal perimetro di SICIET Commesse."""
    f = COMMESSE / ("dist/ia/commesse.json" if aziende.corrente() == "siciet" else "dist/icem/ia/commesse.json")
    try:
        return {c["codice"]: c["capo"] for c in json.loads(f.read_text(encoding="utf-8"))["commesse"]}
    except (FileNotFoundError, KeyError, json.JSONDecodeError):
        return {}


def leggi(conn):
    forn = M["tipo_fornitore"]
    return dict(partite=_sel(conn, "partite", (forn,)), documenti=_sel(conn, "documenti", (forn,)),
                righe_commesse=_sel(conn, "righe_commesse", (forn,)), ordini=_sel(conn, "ordini", (forn,)),
                fornitori=_sel(conn, "fornitori", (forn,)), rc=_sel(conn, "rc", (forn,)), commesse=_sel(conn, "commesse"), allegati=_sel(conn, "allegati"))


def costruisci(raw, capi, oggi=None):
    oggi = oggi or date.today()
    o_s = oggi.isoformat()
    rata_t, chi_t, dare = M["tipo_rata"], M["tipo_chiusura"], M["segno_dare"]
    pag = {int(k): v for k, v in M["pagamenti"].items()}
    tipi = {int(k): v for k, v in M["tipi_documento"].items()}
    senza_capo = CFG["responsabile_senza_capo"]
    nomi = {_s(r[0]): _s(r[1]) for r in raw["fornitori"]}
    piva = {_s(r[0]): re.sub(r"\W", "", _s(r[2])).upper() if len(r) > 2 else "" for r in raw["fornitori"]}
    in_rc = {int(r[0]) for r in raw.get("rc", [])}
    descr_comm = {_s(j): _s(d) for j, d in raw["commesse"]}

    allegati = {}
    for aid, chiave, nome, ext, size in raw["allegati"]:
        m = re.match(r"(PurchaseDocId|PurchaseOrdId):(\d+);", _s(chiave))
        if m:
            allegati.setdefault((m.group(1), int(m.group(2))), []).append(
                dict(id=int(aid), nome=_s(nome), estensione=_s(ext).lower().strip(), dimensione=int(size or 0)))

    partite = {}
    for (pid, cs, docno, docdata, tot, bl_p, nc, tipo, segno, data, data_fp, imp, pt, bl_r) in raw["partite"]:
        p = partite.setdefault(pid, dict(fornitore=_s(cs), doc=_s(docno), data_doc=_d(docdata), totale=_f(tot), nc=str(nc) == "1",
                                         bloccata=str(bl_p) == "1", rate=[], pagato=0.0, pagamento=""))
        v = _f(imp) * (1.0 if segno == dare else -1.0)
        if str(bl_r) == "1":
            p["bloccata"] = True
        if tipo == rata_t:
            p["rate"].append((_d(data_fp) or _d(data), -v))         # fornitore: la rata è in avere (debito, positivo qui)
            p["pagamento"] = p["pagamento"] or pag.get(int(pt or 0), "")
        elif tipo == chi_t:
            p["pagato"] += v                                          # pagamento in dare
    documenti = {}
    for pid, docid, dtipo, docno, docdata, supp, job, imp, tot in raw["documenti"]:
        documenti.setdefault(pid, dict(id=int(docid), tipo=tipi.get(int(dtipo or 0), "Documento"), numero=_s(docno),
                                       data=_d(docdata), fornitore=_s(supp), job=_s(job), imponibile=_f(imp), totale=_f(tot)))
    per_doc = {}
    for docid, job, imp in raw["righe_commesse"]:
        g = _s(job)
        per_doc.setdefault(int(docid), {}).setdefault(g, 0.0)
        per_doc[int(docid)][g] += _f(imp)
    ordini = {}
    for docid, oid, ono in raw["ordini"]:
        ordini.setdefault(int(docid), []).append(dict(id=int(oid), numero=_s(ono), allegati=allegati.get(("PurchaseOrdId", int(oid)), [])))

    fatture = []
    for pid, p in partite.items():
        rate = sorted((d or "9999-12-31", v) for d, v in p["rate"])
        dovuto = sum(v for _, v in rate)
        residuo = round(dovuto - p["pagato"], 2)
        if residuo <= 0.005:
            continue
        cum, scad = 0.0, None
        for d, v in rate:                                             # prima rata non coperta dai pagamenti
            cum += v
            if cum > p["pagato"] + 0.005:
                scad = d
                break
        doc = documenti.get(pid)
        quote = []
        if doc:
            jobs = dict(per_doc.get(doc["id"]) or ({doc["job"]: doc["imponibile"]} if doc["job"] else {}))
            if "" in jobs and len(jobs) > 1:                          # righe senza commessa (trasporto, spese…): alla commessa
                senza = jobs.pop("")                                  # della testata o, se manca, a quella prevalente
                dest = doc["job"] if doc["job"] in jobs else max(jobs, key=lambda j: abs(jobs[j]))
                jobs[dest] += senza
            tot_j = sum(v for v in jobs.values()) or 0.0
            per_g = {}
            for j, v in jobs.items():
                per_g.setdefault(j[:5] if j else "", [0.0, set()])
                per_g[j[:5] if j else ""][0] += v
                if j:
                    per_g[j[:5]][1].add(j)
            for g, (v, varianti) in sorted(per_g.items(), key=lambda kv: -abs(kv[1][0])):
                capo = capi.get(g) if g else None
                quote.append(dict(commessa=g or "", varianti=sorted(varianti), descrizione=descr_comm.get(g, "") if g else "",
                                  imponibile=round(v, 2), quota=round(v / tot_j, 4) if tot_j else 1.0,
                                  responsabile=capo or senza_capo, capo=bool(capo)))
        if not quote:
            quote = [dict(commessa="", varianti=[], descrizione="", imponibile=round(doc["imponibile"], 2) if doc else None,
                          quota=1.0, responsabile=senza_capo, capo=False)]
        giorni = (date.fromisoformat(scad) - oggi).days if scad and scad < "9999" else None
        fatture.append(dict(
            id=int(pid), documento_id=doc["id"] if doc else None, tipo=doc["tipo"] if doc else ("Nota di credito" if p["nc"] else "Partita"),
            numero=doc["numero"] if doc else p["doc"], numero_fornitore=p["doc"], data=doc["data"] if doc else p["data_doc"],
            fornitore_codice=p["fornitore"], fornitore=nomi.get(p["fornitore"], p["fornitore"]), fornitore_piva=piva.get(p["fornitore"], ""),
            reverse_charge=bool(doc and doc["id"] in in_rc),
            imponibile=round(doc["imponibile"], 2) if doc else None, totale=round(doc["totale"] if doc else p["totale"], 2),
            da_pagare=residuo, scadenza=scad if scad and scad < "9999" else None, giorni_alla_scadenza=giorni,
            scaduta=giorni is not None and giorni < 0, bloccata_mago=p["bloccata"], pagamento=p["pagamento"],
            scadenza_sospetta=bool(scad and scad < "9999" and (doc["data"] if doc else p["data_doc"]) and scad < (doc["data"] if doc else p["data_doc"])),
            commesse=quote, responsabili=sorted({q["responsabile"] for q in quote}),
            allegati=allegati.get(("PurchaseDocId", doc["id"]), []) if doc else [], ordini=ordini.get(doc["id"], []) if doc else []))
    fatture.sort(key=lambda f: (f["scadenza"] or "9999", f["fornitore"]))
    return dict(estratto_il=datetime.now().isoformat(timespec="seconds"), oggi=o_s, fatture=fatture,
                capi_elenco=sorted({str(v) for v in capi.values() if v}))     # tra cui scegliere in caso di riassegnazione


def estrai():
    conn = connetti()
    try:
        raw = leggi(conn)
    finally:
        conn.close()
    dati = costruisci(raw, capi_commesse())
    out = aziende.percorso(RADICE / "data/fatture.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out)
    n_all = sum(1 for f in dati["fatture"] if f["allegati"])
    print(f"Estrazione {aziende.corrente().upper()} {dati['estratto_il']}: {len(dati['fatture'])} fatture fornitori da pagare, {n_all} con allegati -> {out}")
    from pagamenti import decisioni
    try:
        soglia = float(json.loads(aziende.percorso(RADICE / "data/impostazioni.json").read_text(encoding="utf-8")).get("soglia_euro"))
    except (FileNotFoundError, TypeError, ValueError, json.JSONDecodeError):
        soglia = float(CFG["impostazioni"]["soglia_euro"])
    n = decisioni.solleciti(dati["fatture"], soglia)
    print(f"Avvisi ai capi registrati: {n}")
    if aziende.corrente() == "siciet":
        try:
            from pagamenti import quartaevo
            q = quartaevo.aggiorna(RADICE / "data/quartaevo.json")
            print(f"Quartaevo: documenti di {len(q['fornitori'])} fornitori")
        except Exception as e:                                  # noqa: BLE001 - Quartaevo spento: restano gli ultimi dati letti
            print(f"Quartaevo non letto: {type(e).__name__} {str(e)[:120]}")
    avvisa_documenti(dati["fatture"])
    from pagamenti import posta_invio
    print(f"Mail spedite: {posta_invio.spedisci()}")


def avvisa_documenti(fatture):
    """Una mail riepilogativa all'Amministrazione con i documenti dei subappaltatori in scadenza o scaduti (una volta per documento)."""
    from pagamenti import decisioni, documenti
    righe = documenti.avvisi_scadenza(fatture)
    if not righe:
        return
    eur = lambda v: f"{v:,.0f} €".replace(",", ".")
    scaduti = [r for r in righe if r[3] < 0]
    in_scad = [r for r in righe if r[3] >= 0]
    corpo = ["Documenti dei subappaltatori da rinnovare (fornitori con fatture ancora da pagare):", ""]
    for titolo, gruppo in (("SCADUTI", scaduti), ("IN SCADENZA", in_scad)):
        if gruppo:
            corpo.append(titolo)
            corpo += [f"- {n}: {t} {'scaduto il' if g < 0 else 'scade il'} {s[8:10]}/{s[5:7]}/{s[:4]}"
                      f" ({'da ' + str(-g) + ' gg' if g < 0 else 'tra ' + str(g) + ' gg'}) · {k} fatt. aperte, {eur(imp)}" for n, t, s, g, k, imp in gruppo]
            corpo.append("")
    corpo += ["Apri SICIET Pagamenti Fornitori, scegli la fattura del fornitore e carica il documento aggiornato:", decisioni.A.get("indirizzo_pagina", "")]
    ogg = f"Documenti subappaltatori: {len(scaduti)} scaduti, {len(in_scad)} in scadenza" if scaduti else f"Documenti subappaltatori: {len(in_scad)} in scadenza"
    decisioni.registra_mail(f"{documenti.CFG['avvisi_a']} (indirizzo da AD)", ogg, "\n".join(corpo), "avviso_documenti")


def estrai_tutte():
    """SICIET e ICEM; un problema su una non ferma l'altra."""
    errori = 0
    for a in aziende.AZIENDE:
        try:
            with aziende.per(a):
                estrai()
        except Exception as e:                                  # noqa: BLE001
            errori += 1
            print(f"ERRORE estrazione {a.upper()}: {type(e).__name__} {str(e)[:200]}")
    if errori:
        sys.exit(1)


_anag = {"t": 0, "d": []}


def anagrafica_fornitori(max_eta=600):
    """Tutti i fornitori di Mago con partita IVA (sola lettura): [(piva, nome)], in cache per 10 minuti."""
    import time
    if _anag["d"] and time.time() - _anag["t"] < max_eta:
        return _anag["d"]
    conn = connetti()
    try:
        c = conn.cursor()
        c.execute("SELECT TaxIdNumber, CompanyName FROM MA_CustSupp WHERE CustSuppType = ? AND TaxIdNumber <> ''", (M["tipo_fornitore"],))
        _anag.update(t=time.time(), d=[(_s(p), _s(n)) for p, n in c.fetchall()])
        return _anag["d"]
    finally:
        conn.close()


def ordini_fornitore(piva, dal="2024-01-01"):
    """Ordini di acquisto del fornitore citati nelle righe delle sue fatture dal `dal` (sola lettura):
    [dict(numero, commessa, fatturato, fatture, primo, ultimo)]; le tabelle degli ordini non sono leggibili con questo accesso."""
    if not piva:
        return []
    conn = connetti()
    try:
        c = conn.cursor()
        c.execute("SELECT d.PurchaseOrdNo, d.Job, SUM(d.TaxableAmount), COUNT(DISTINCT h.PurchaseDocId), MIN(h.DocumentDate), MAX(h.DocumentDate) "
                  "FROM MA_PurchaseDocDetail d JOIN MA_PurchaseDoc h ON h.PurchaseDocId = d.PurchaseDocId "
                  "JOIN MA_CustSupp s ON s.CustSupp = h.Supplier AND s.CustSuppType = ? "
                  "WHERE s.TaxIdNumber = ? AND d.PurchaseOrdNo IS NOT NULL AND d.PurchaseOrdNo <> '' AND h.DocumentDate >= ? "
                  "GROUP BY d.PurchaseOrdNo, d.Job ORDER BY MAX(h.DocumentDate) DESC", (M["tipo_fornitore"], piva, dal))
        return [dict(numero=_s(n), commessa=_s(j), fatturato=_f(imp), fatture=int(nf), primo=_d(a), ultimo=_d(b)) for n, j, imp, nf, a, b in c.fetchall()]
    finally:
        conn.close()


def cerca_fornitori(testo, n=15):
    """Anagrafica fornitori di Mago (sola lettura): per nome o partita IVA -> [(piva, nome)]."""
    testo = (testo or "").strip()
    if len(testo) < 3:
        return []
    conn = connetti()
    try:
        c = conn.cursor()
        c.execute("SELECT TOP (?) TaxIdNumber, CompanyName FROM MA_CustSupp WHERE CustSuppType = ? AND TaxIdNumber <> '' "
                  "AND (CompanyName LIKE ? OR TaxIdNumber LIKE ?) ORDER BY CompanyName", (n, M["tipo_fornitore"], f"%{testo}%", f"%{testo}%"))
        return [dict(piva=_s(p), nome=_s(nm)) for p, nm in c.fetchall()]
    finally:
        conn.close()


def email_fornitore(piva):
    """L'indirizzo mail del fornitore dall'anagrafica di Mago (sola lettura), per proporlo come destinatario; vuoto se manca o Mago non risponde."""
    piva = (piva or "").strip()
    if not piva:
        return ""
    try:
        conn = connetti()
        try:
            c = conn.cursor()
            c.execute("SELECT TOP (1) EMail FROM MA_CustSupp WHERE CustSuppType = ? AND TaxIdNumber = ? AND EMail <> ''", (M["tipo_fornitore"], piva))
            r = c.fetchone()
            return _s(r[0]).strip() if r else ""
        finally:
            conn.close()
    except Exception:
        return ""


def dettaglio(documento_id):
    tipi_r = {int(k): v for k, v in M["tipi_riga"].items()}
    conn = connetti()
    try:
        t = _sel(conn, "testata", (int(documento_id),))
        if not t:
            return None
        docid, dtipo, docno, docdata, supp, job, pid, imp, iva, tot = t[0]
        righe = _sel(conn, "righe", (int(documento_id),))
        nomi = {_s(r[0]): _s(r[1]) for r in _sel(conn, "fornitori", (M["tipo_fornitore"],))}
    finally:
        conn.close()
    tipi = {int(k): v for k, v in M["tipi_documento"].items()}
    return dict(
        id=int(docid), tipo=tipi.get(int(dtipo or 0), "Documento"), numero=_s(docno), data=_d(docdata),
        fornitore=nomi.get(_s(supp), _s(supp)), commessa=_s(job), imponibile=_f(imp), iva=_f(iva), totale=_f(tot),
        righe=[dict(riga=int(ln or 0), tipo=tipi_r.get(int(lt or 0), ""), descrizione=_s(de), articolo=_s(it), um=_s(um), quantita=_f(q),
                    prezzo=_f(pu), sconto=_s(sc), imponibile=_f(ti), iva=_f(ta), commessa=_s(jb), ordine=_s(on),
                    posizione_ordine=int(op or 0), bolla=_s(bl))
               for ln, lt, de, it, um, q, pu, sc, ti, ta, jb, on, op, bl in righe])


def allegato(allegato_id, max_mb=30):
    """File dall'archivio documentale (solo allegati di acquisto: lo garantisce la vista)."""
    conn = connetti()
    try:
        r = _sel(conn, "file", (int(allegato_id),))
    finally:
        conn.close()
    if not r:
        return None
    nome, ext, contenuto, chiave = r[0]
    if not re.match(r"(PurchaseDocId|PurchaseOrdId):\d+;", _s(chiave)) or contenuto is None or len(contenuto) > max_mb * 1048576:
        return None
    return dict(nome=_s(nome), estensione=_s(ext).lower().strip(), contenuto=bytes(contenuto))


if __name__ == "__main__":
    estrai_tutte()
