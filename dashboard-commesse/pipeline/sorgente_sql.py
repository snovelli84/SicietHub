"""Estrazione diretta da Mago4 (SQL Server) in SOLA LETTURA.

Legge le tabelle di Mago, applica le regole dell'azienda e produce lo stesso dataset che prima arrivava
dai file esportati. Le query usano solo SELECT (c'è un controllo che rifiuta tutto il resto) e sono scritte in
SQL standard, così si possono provare anche su SQLite nei test.

Regole verificate sui dati reali:
  * ricavi  = IM_JobsCostsRevenuesSummary, tipo documento «fatture» PIÙ «fatture di acconto» MENO «note di credito»
             (la fattura finale contiene una riga negativa «Acconto…» che storna l'acconto: niente doppio conteggio)
  * costi   = somma di TotalCosts
  * periodi = dal 2008 al mese corrente (righe con anni impossibili o futuri si escludono e si segnalano)
  * ordine  = TaxableAmount delle righe d'ordine non annullate
  * fatturato su ordini = TaxableAmount delle righe di fattura collegate a un ordine (SaleOrdId <> 0)
"""
import json
import re
import unicodedata
from pathlib import Path
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime

Q = {
    "commesse": "SELECT Job, Description, Customer, CreationDate, DeliveryDate, IM_JobStatus, Disabled, JobType, ParentJob, GroupCode FROM MA_Jobs",
    "responsabili": "SELECT Job, Manager FROM IM_JobsSummary",
    "storico_stati": "SELECT Job, Line, JobStatus, ChangeStatusDate FROM IM_JobsHistoryStates",
    "clienti": "SELECT CustSupp, CompanyName FROM MA_CustSupp WHERE CustSuppType = ?",
    "costi_ricavi": ("SELECT Job, PeriodYear, PeriodMonth, DocumentType, SUM(TotalCosts), SUM(TotalRevenues) "
                     "FROM IM_JobsCostsRevenuesSummary GROUP BY Job, PeriodYear, PeriodMonth, DocumentType"),
    "ordini": ("SELECT d.Job, SUM(d.TaxableAmount), MAX(d.ExpectedDeliveryDate), MAX(o.OrderDate), COUNT(*) "
               "FROM MA_SaleOrdDetails d JOIN MA_SaleOrd o ON o.SaleOrdId = d.SaleOrdId "
               "WHERE d.Cancelled = '0' GROUP BY d.Job"),
    # Costi dai DOCUMENTI, come la Cronostoria (vista Vw_EstrattoContoVariantiFATT): bolle di carico, fatture di acquisto,
    # fatture acconto, DDT e resi a fornitore; il segno viene da ActionOnEconomicAnalysis (6291457 somma, 6291458 sottrae).
    "costi_documenti": ("SELECT CommessaAcq, DtaDocAcq, EnumTipoDocumento, ActionOnEconomicAnalysis, SUM(ImponibileAcq) "
                        "FROM Vw_EstrattoContoVariantiFATT WHERE Annullato = 0 "
                        "AND EnumTipoDocumento IN (6684684, 6684685, 6684707, 6684681, 6684706, 6684703, 6684772) "
                        "GROUP BY CommessaAcq, DtaDocAcq, EnumTipoDocumento, ActionOnEconomicAnalysis"),
    # Ordini a fornitore ancora aperti (righe non consegnate): è la voce «Ordinato Fornitore» della Cronostoria
    "ordini_fornitore_aperti": ("SELECT CommessaAcq, SUM(ImponibileAcq) FROM Vw_EstrattoContoVariantiFATT "
                                "WHERE Annullato = 0 AND EnumTipoDocumento = 6684687 AND Consegnato = 0 GROUP BY CommessaAcq"),
    # Ore dei rapportini: ore (in secondi) / 3600 x tariffa oraria registrata sul rapportino
    "costi_rapportini": ("SELECT d.Job, r.WorkingReportDate, SUM(d.OrdinaryHours/3600.0*d.OrdinaryCost "
                         "+ d.OvertimeHours/3600.0*d.OvertimeCost + d.TravelHours/3600.0*d.TravelCost "
                         "+ d.VacationLeaveHours/3600.0*d.VacationLeaveCost + d.SickLeaveHours/3600.0*d.SickLeaveCost), "
                         "SUM(d.TotalHours)/3600.0 "
                         "FROM IM_WorkingReportsDetails d JOIN IM_WorkingReports r ON r.WorkingReportId = d.WorkingReportId "
                         "WHERE d.IsOnJobEconomicAnalysis = 1 GROUP BY d.Job, r.WorkingReportDate"),
    # Fatture emesse (vista della Cronostoria): fatture, note di credito, fatture accompagnatorie
    "fatture_emesse": ("SELECT CommessaAcq, DtaDocAcq, NrDocAcq, EnumTipoDocumento, SUM(ImponibileAcq) "
                       "FROM Vw_EstrattoContoVariantiFATT WHERE Annullato = 0 AND EnumTipoDocumento IN (6684677, 6684678, 6684679) "
                       "GROUP BY CommessaAcq, DtaDocAcq, NrDocAcq, EnumTipoDocumento"),
    # strumento di confronto con le Cronostorie (tools/leggi_cronostoria.py): costi di UNA commessa per tipo documento
    "costi_commessa_documenti": ("SELECT EnumTipoDocumento, ActionOnEconomicAnalysis, SUM(ImponibileAcq) "
                                 "FROM Vw_EstrattoContoVariantiFATT WHERE Annullato = 0 AND CommessaAcq LIKE ? "
                                 "GROUP BY EnumTipoDocumento, ActionOnEconomicAnalysis"),
    "costi_commessa_rapportini": ("SELECT SUM(OrdinaryHours/3600.0*OrdinaryCost + OvertimeHours/3600.0*OvertimeCost "
                                  "+ TravelHours/3600.0*TravelCost + VacationLeaveHours/3600.0*VacationLeaveCost "
                                  "+ SickLeaveHours/3600.0*SickLeaveCost) FROM IM_WorkingReportsDetails "
                                  "WHERE IsOnJobEconomicAnalysis = 1 AND Job LIKE ?"),
    "fresco_riepilogo": "SELECT MAX(TBModified) FROM IM_JobsCostsRevenuesSummary",
    "fresco_rapportini": "SELECT MAX(TBModified) FROM IM_WorkingReports",
    "fresco_doc_vendita": "SELECT MAX(TBModified) FROM MA_SaleDoc",
    "fresco_doc_acquisto": "SELECT MAX(TBModified) FROM MA_PurchaseDoc",
    "fresco_movimenti_magazzino": "SELECT MAX(TBModified) FROM MA_InventoryEntries",
    # le note di credito (partita con CreditNote = 1) tolgono dal fatturato: prima venivano sommate in positivo
    "fatturato_su_ordini": ("SELECT d.Job, SUM(CASE WHEN p.CreditNote = '1' THEN -d.TaxableAmount ELSE d.TaxableAmount END) "
                            "FROM MA_SaleDocDetail d LEFT JOIN MA_SaleDoc h ON h.SaleDocId = d.SaleDocId "
                            "LEFT JOIN MA_PyblsRcvbls p ON p.PymtSchedId = h.PymtSchedId AND p.PymtSchedId <> 0 "
                            "WHERE d.SaleOrdId IS NOT NULL AND d.SaleOrdId <> 0 "
                            # i documenti di trasporto (3407873, 3407888) richiamano l'ordine ma non sono fatture: contati due volte
                            "AND (h.DocumentType IS NULL OR h.DocumentType NOT IN (3407873, 3407888)) GROUP BY d.Job"),
    # Fatture di acconto (tipo documento di vendita dedicato): la commessa è sulla riga, non sempre in testata
    "acconti_emessi": ("SELECT d.Job, h.DocumentDate, h.DocNo, SUM(d.TaxableAmount) FROM MA_SaleDocDetail d "
                       "JOIN MA_SaleDoc h ON h.SaleDocId = d.SaleDocId WHERE h.DocumentType = ? "
                       "AND d.Job IS NOT NULL AND d.Job <> '' GROUP BY d.Job, h.DocumentDate, h.DocNo"),
    # Incassi (partite clienti): fattura -> partita (PymtSchedId) -> rate (scadenze) e incassi
    "incassi_testate": ("SELECT h.SaleDocId, h.DocNo, h.DocumentDate, h.DocumentType, h.PymtSchedId, p.TotalAmount, p.Settled, p.CreditNote "
                        "FROM MA_SaleDoc h JOIN MA_PyblsRcvbls p ON p.PymtSchedId = h.PymtSchedId WHERE h.PymtSchedId <> 0"),
    "incassi_rate": ("SELECT d.PymtSchedId, d.InstallmentType, d.InstallmentDate, d.Amount, d.InstallmentNo, d.PaymentTerm FROM MA_PyblsRcvblsDetails d "
                     "JOIN MA_SaleDoc h ON h.PymtSchedId = d.PymtSchedId WHERE h.PymtSchedId <> 0"),
    "incassi_righe": ("SELECT d.SaleDocId, d.Job, SUM(d.TaxableAmount) FROM MA_SaleDocDetail d "
                      "JOIN MA_SaleDoc h ON h.SaleDocId = d.SaleDocId WHERE h.PymtSchedId <> 0 GROUP BY d.SaleDocId, d.Job"),
    # Cash flow di commessa (vista di Mago usata dal report «Cash Flow»): partite clienti e fornitori con la commessa
    # sulla riga, più le ore dei rapportini come uscite (Notes = 'Rapportino', senza partita reale)
    # ATTENZIONE: se un documento riguarda più commesse la vista ripete l'importo INTERO della rata su ognuna;
    # SumTotalAmount è la quota della commessa sul totale del documento e serve a ripartire (vedi _cash_flow_per_gruppo)
    "cashflow": ("SELECT Job, CustSuppType, PymtSchedId, InstallmentType, DebitCreditSign, InstallmentDate, PayableAmountInBaseCurr, "
                 "CASE WHEN CAST(Notes AS NVARCHAR(50)) = 'Rapportino' THEN 1 ELSE 0 END, SumTotalAmount, InstallmentNo, PaymentTerm "
                 "FROM Vw_MA_PyblsRcvblsDetails WHERE Job IS NOT NULL AND Job <> ''"),
    # Descrizioni ufficiali delle tipologie (gruppi commessa)
    "tipologie_nomi": "SELECT GroupCode, Description FROM MA_JobGroups",
    # Storni degli acconti nelle fatture finali: righe negative la cui descrizione inizia con «Acconto»
    "storni_acconto": ("SELECT d.Job, SUM(d.TaxableAmount) FROM MA_SaleDocDetail d "
                       "JOIN MA_SaleDoc h ON h.SaleDocId = d.SaleDocId WHERE h.DocumentType <> ? "
                       "AND d.TaxableAmount < 0 AND d.Description LIKE 'Acconto%' GROUP BY d.Job"),
}


def _select(conn, nome, params=()):
    sql = Q[nome]
    if not sql.lstrip().upper().startswith("SELECT"):
        raise RuntimeError("Sono ammesse solo query di lettura (SELECT).")
    cur = conn.cursor()
    cur.execute(sql, params)
    righe = cur.fetchall()
    cur.close()
    return righe


def _data(x):
    """datetime/stringa -> 'aaaa-mm-gg'. La data 'vuota' di Mago (1799-12-31) diventa None."""
    if x is None:
        return None
    s = x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else str(x)[:10]
    return None if s < "1900-01-01" else s


def _f(x):
    return float(x) if x is not None else 0.0


# ---------------------------------------------------------------- connessione
def password(cfg_sql):
    import os
    pw = os.environ.get(cfg_sql.get("password_env", "SICIET_SQL_PASSWORD"))
    if pw:
        return pw
    if sys.platform == "darwin" and cfg_sql.get("keychain_servizio"):      # Portachiavi di macOS
        r = subprocess.run(["security", "find-generic-password", "-s", cfg_sql["keychain_servizio"], "-w"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return r.stdout.strip()
    raise RuntimeError("Password SQL non trovata: impostala nella variabile %s o nel Portachiavi (servizio '%s')."
                       % (cfg_sql.get("password_env"), cfg_sql.get("keychain_servizio")))


def connetti(cfg_sql):
    import pyodbc  # noqa: F401  (installato solo dove serve: pip install pyodbc)
    stringa = (f"DRIVER={{{cfg_sql['driver']}}};SERVER={cfg_sql['server']};DATABASE={cfg_sql['database']};"
               f"UID={cfg_sql['utente']};PWD={password(cfg_sql)};ApplicationIntent=ReadOnly;"
               f"Encrypt={'yes' if cfg_sql.get('cifratura', True) else 'no'};"
               f"TrustServerCertificate={'yes' if cfg_sql.get('fidati_certificato', True) else 'no'}")
    conn = pyodbc.connect(stringa, readonly=True, timeout=30)
    return conn


TIPI_COSTO = {6684684: "Materiali (bolle di carico)", 6684685: "Fatture di acquisto", 6684707: "Fatture acconto",
              6684681: "DDT (prelievi da magazzino)", 6684706: "Resi a fornitore", 6684703: "Resi da cliente",
              6684772: "Spese e materiali da rapportino"}
TIPI_FATTURA = {6684677: "Fattura", 6684678: "Nota di credito", 6684679: "Fattura accompagnatoria"}


# ---------------------------------------------------------------- lettura
def _dt(x):
    if x is None:
        return None
    if hasattr(x, "isoformat"):
        return x.replace(microsecond=0)
    try:
        return datetime.fromisoformat(str(x)[:19])
    except ValueError:
        return None


def _fresco(conn, nome):
    """Data dell'ultima modifica di una tabella; None se la tabella non esiste in questa versione di Mago."""
    try:
        r = _select(conn, "fresco_" + nome)
        return _dt(r[0][0]) if r else None
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return None


FRESCHEZZA = ("riepilogo", "rapportini", "doc_vendita", "doc_acquisto", "movimenti_magazzino")


def _select_facoltativa(conn, nome):
    """Come _select, ma se la tabella non è leggibile (permesso mancante) restituisce [] invece di fermare l'aggiornamento."""
    try:
        return _select(conn, nome)
    except Exception as e:                       # noqa: BLE001  pyodbc/sqlite: errori diversi
        print(f"Avviso: lettura facoltativa '{nome}' non riuscita ({str(e)[:80]}): uso i valori in configurazione.")
        return []


def nomi_tipologie(raw, s):
    """Descrizioni delle tipologie: quelle di Mago (MA_JobGroups) se disponibili, altrimenti config/soglie.json."""
    nomi = dict(s.get("tipologie_commessa") or {})
    for cod, descr in raw.get("tipologie_nomi", []) or []:
        cod, descr = (cod or "").strip(), (descr or "").strip()
        if cod and descr:
            nomi[cod] = descr[:1].upper() + descr[1:].lower()
    return nomi


def _allegati_vendite(conn, s):
    """Fatture di vendita che hanno un PDF nell'archivio documentale (vista vw_SICIET_AllegatiVendite, facoltativa)."""
    dms = re.sub(r"_M4$", "_DMS_M4", s.get("database", ""))
    Q["allegati_vendite"] = f"SELECT PrimaryKeyValue FROM {dms}.dbo.vw_SICIET_AllegatiVendite WHERE ExtensionType = '.pdf'"
    return _select_facoltativa(conn, "allegati_vendite")


def _leggi_una_volta(conn, cfg):
    s = cfg["sql"]
    return dict(
        commesse=_select(conn, "commesse"),
        responsabili=_select(conn, "responsabili"),
        storico=_select(conn, "storico_stati"),
        clienti=_select(conn, "clienti", (s["tipo_cliente_enum"],)),
        costi_ricavi=_select(conn, "costi_ricavi"),
        ordini=_select(conn, "ordini"),
        fatt_ordini=_select(conn, "fatturato_su_ordini"),
        costi_documenti=_select(conn, "costi_documenti"),
        costi_rapportini=_select(conn, "costi_rapportini"),
        ordini_fornitore_aperti=_select(conn, "ordini_fornitore_aperti"),
        fatture_emesse=_select(conn, "fatture_emesse"),
        acconti=_select(conn, "acconti_emessi", (s["doc_vendita_acconto"],)),
        storni_acconto=_select(conn, "storni_acconto", (s["doc_vendita_acconto"],)),
        incassi_testate=_select(conn, "incassi_testate"),
        incassi_rate=_select(conn, "incassi_rate"),
        incassi_righe=_select(conn, "incassi_righe"),
        cashflow=_select(conn, "cashflow"),
        tipologie_nomi=_select_facoltativa(conn, "tipologie_nomi"),
        allegati_vendite=_allegati_vendite(conn, s),
    )


def leggi(conn, cfg, tentativi=3):
    """Lettura coerente: se il riepilogo viene ricalcolato mentre leggo (data di modifica diversa prima e dopo),
    riparte da capo. Aggiunge la data dell'ultima modifica di riepilogo e documenti (per controllare la freschezza)."""
    for n in range(1, tentativi + 1):
        prima = _fresco(conn, "riepilogo")
        raw = _leggi_una_volta(conn, cfg)
        dopo = _fresco(conn, "riepilogo")
        if prima == dopo:
            break
    raw["lettura_coerente"] = prima == dopo
    raw["tentativi"] = n
    raw["modifiche"] = {k: _fresco(conn, k) for k in FRESCHEZZA}
    return raw


def costi_commessa_documenti(conn, codice):
    return _select(conn, "costi_commessa_documenti", (codice + "%",))


def costi_commessa_rapportini(conn, codice):
    return _select(conn, "costi_commessa_rapportini", (codice + "%",))


def freschezza(raw, cfg, adesso=None):
    """Quanto è aggiornato il riepilogo che la dashboard legge.
    Un documento nuovo di oggi è normale (il riepilogo si ricalcola a parte): l'allarme scatta sul RITARDO."""
    adesso = adesso or datetime.now()
    max_ore = cfg["sql"].get("ricalcolo_max_ore", 36)
    mod = raw.get("modifiche", {})
    ric = mod.get("riepilogo")
    dopo = sorted(k for k, v in mod.items() if k != "riepilogo" and v and ric and v > ric)
    ritardo = round((adesso - ric).total_seconds() / 3600, 1) if ric else None
    stato = "sconosciuto" if ric is None else ("scaduto" if ritardo > max_ore else "ok")
    return dict(ricalcolo_il=ric.isoformat(timespec="seconds") if ric else None, ritardo_ore=ritardo, soglia_ore=max_ore,
                stato=stato, documenti_dopo_ricalcolo=dopo, lettura_coerente=raw.get("lettura_coerente", True),
                ultime_modifiche={k: (v.isoformat(timespec="seconds") if v else None) for k, v in mod.items()})


# ---------------------------------------------------------------- regole
def _incassi_per_gruppo(raw, s, oggi, pref, gruppo):
    """Per ogni commessa (gruppo) l'elenco delle fatture con scadenza e incassi, in imponibile.
    Le partite di Mago sono IVA compresa: incassato e scaduto si riportano sull'imponibile della commessa nella stessa
    proporzione (fattura incassata al 40% -> 40% dell'imponibile). Fatture con più commesse: ripartite per imponibile di riga."""
    rata_t, inc_t = s.get("partite_rata", 5505024), s.get("partite_incasso", 5505025)
    tipi = {int(k): v for k, v in (s.get("tipi_doc_vendita") or {}).items()}
    riba = s.get("pagamento_riba", 2686981)
    oggi_s = oggi.isoformat()
    rate, incassi, info_rata, riba_future = defaultdict(list), defaultdict(list), {}, set()
    righe_r = raw.get("incassi_rate", [])
    for pid, tipo, data, imp, *x in righe_r:
        if tipo == rata_t:
            info_rata[(pid, x[0] if x else None)] = (_data(data), x[1] if len(x) > 1 else None)
    for pid, tipo, data, imp, *x in righe_r:
        d = _data(data)
        if tipo == rata_t:
            rate[pid].append((d, _f(imp)))
        elif tipo == inc_t:
            scad, pt = info_rata.get((pid, x[0] if x else None), (None, None))
            if pt == riba and scad:                        # RiBa mai anticipate: incassate alla scadenza, non alla presentazione
                if scad > oggi_s:
                    riba_future.add(pid)                   # presentata ma non ancora scaduta: non è un incasso
                    continue
                d = scad
            incassi[pid].append((d, _f(imp)))
    con_pdf = {int(m[1]) for (pk,) in raw.get("allegati_vendite", []) for m in [re.match(r"SaleDocId:(\d+);", pk or "")] if m}
    righe = defaultdict(dict)
    for sid, job, imp in raw.get("incassi_righe", []):
        if job:
            righe[sid][job] = righe[sid].get(job, 0.0) + _f(imp)
    giorni = lambda a, b: (date.fromisoformat(b) - date.fromisoformat(a)).days
    out = defaultdict(list)
    visti = set()
    for sid, nr, data, tipo, pid, tot, saldata, nc in raw.get("incassi_testate", []):
        if sid in visti or not righe.get(sid):
            continue
        visti.add(sid)
        sgn = -1.0 if str(nc) == "1" else 1.0   # nota di credito: in negativo (compensa le fatture: incassato netto corretto)
        R = sorted(x for x in rate.get(pid, []) if x[0])
        tot_l = sum(v for _, v in R) or _f(tot)
        if tot_l <= 0:
            continue
        pagato = sum(v for _, v in incassi.get(pid, []))
        saldata = str(saldata) == "1" and pid not in riba_future   # Mago la segna saldata già alla presentazione della RiBa
        inc_l = tot_l if saldata else min(pagato, tot_l)
        res_l = round(tot_l - inc_l, 2)
        cum, scadenza, scad_l = 0.0, None, 0.0
        for d, v in R:                       # prima rata non coperta dagli incassi = prossima scadenza aperta
            cum += v
            if cum > inc_l + 0.005 and scadenza is None:
                scadenza = d
            if d < oggi_s:
                scad_l = cum
        scad_l = round(min(res_l, max(0.0, scad_l - inc_l)), 2) if res_l > 0.005 else 0.0
        I = sorted(x for x in incassi.get(pid, []) if x[0])
        d_inc = I[-1][0] if I else None
        # ritardo: per ogni rata, giorni tra la scadenza e l'incasso che la copre (cumulato); rata non coperta e scaduta: fino a oggi
        ritardo, cum_r, cum_i, it = 0, 0.0, 0.0, iter(I)
        coperta_il = None
        for d, v in R:
            cum_r += v
            while cum_i < cum_r - 0.005:
                nxt = next(it, None)
                if nxt is None:
                    break
                cum_i += nxt[1]; coperta_il = nxt[0]
            if cum_i >= cum_r - 0.005 and coperta_il:
                ritardo = max(ritardo, giorni(d, coperta_il))
            elif not saldata and d < oggi_s:
                ritardo = max(ritardo, giorni(d, oggi_s))
        if res_l <= 0.005:
            scadenza = R[0][0] if R else None
        imp_tot = sum(righe[sid].values())
        if abs(imp_tot) < 0.005:
            continue
        per_g = defaultdict(float)
        for job, imp in righe[sid].items():
            if not job.startswith(pref):
                per_g[gruppo(job)] += imp
        for g, imp in per_g.items():
            q = imp / imp_tot
            k = imp / tot_l                  # da IVA compresa a imponibile della commessa
            nota = sgn < 0
            out[g].append(dict(id=int(sid), pdf=int(sid) in con_pdf, data=_data(data), nr=str(nr or "").strip(),
                               tipo="Nota di credito" if nota else tipi.get(int(tipo or 0), "Fattura"),
                               imponibile=round(sgn * abs(imp), 2), quota=round(q, 4), scadenza=scadenza,
                               saldata=res_l <= 0.005, incassato=round(sgn * inc_l * abs(k), 2), residuo=round(sgn * res_l * abs(k), 2),
                               scaduto=0.0 if nota else round(scad_l * k, 2), data_incasso=d_inc, giorni_ritardo=0 if nota else ritardo))
    return out


def _cash_flow_per_gruppo(raw, s, oggi, pref, gruppo):
    """Cash flow per commessa e per mese: incassi da clienti, pagamenti a fornitori, personale (rapportini) già avvenuti;
    incassi e pagamenti previsti (parte non ancora chiusa delle rate, alla data di scadenza; se scaduta, nel mese corrente).
    Importi delle partite IVA compresa (sono flussi di cassa); il personale è al costo orario dei rapportini."""
    cli_t = s["tipo_cliente_enum"]
    rata_t, chi_t = s.get("partite_rata", 5505024), s.get("partite_incasso", 5505025)
    dare, avere = s.get("segno_dare", 4980736), s.get("segno_avere", 4980737)
    mese_oggi = oggi.strftime("%Y-%m")
    out = defaultdict(lambda: dict(mesi=defaultdict(lambda: [0.0] * 5), scaduto_clienti=0.0, scaduto_fornitori=0.0, date_errate=0))
    partite = defaultdict(lambda: dict(rate=[], chiuso=0.0, cli=True, g=None))
    righe = raw.get("cashflow", [])
    # quota di ogni commessa sul documento: la vista ripete la rata intera per ogni commessa del documento
    quote = defaultdict(dict)
    for job, tipo_cs, pid, tipo, segno, data, imp, rapp, *st in righe:
        if job and int(rapp or 0) != 1:
            quote[(pid, tipo_cs)][job] = abs(_f(st[0])) if st else 0.0
    def quota(pid, tipo_cs, job):
        q = quote[(pid, tipo_cs)]
        if len(q) <= 1:
            return 1.0
        tot = sum(q.values())
        return q[job] / tot if tot > 0 else 1.0 / len(q)
    riba = s.get("pagamento_riba", 2686981)
    info_rata = {}
    for job, tipo_cs, pid, tipo, segno, data, imp, rapp, *st in righe:
        if tipo == rata_t and int(rapp or 0) != 1:
            info_rata[(pid, st[1] if len(st) > 1 else None)] = (_data(data), st[2] if len(st) > 2 else None)
    for job, tipo_cs, pid, tipo, segno, data, imp, rapp, *st in righe:
        if not job or job.startswith(pref):
            continue
        g, d, v = gruppo(job), _data(data), _f(imp)
        if tipo == chi_t and tipo_cs == cli_t and int(rapp or 0) != 1:
            scad, pt = info_rata.get((pid, st[1] if len(st) > 1 else None), (None, None))
            if pt == riba and scad:                        # RiBa clienti: incasso alla scadenza (non vengono anticipate)
                if scad > oggi.isoformat():
                    continue                               # presentata, non ancora scaduta: resta tra gli incassi previsti
                d = scad
        if int(rapp or 0) != 1:
            v *= quota(pid, tipo_cs, job)
        if not d:
            out[g]["date_errate"] += 1
            continue
        if int(rapp or 0) == 1:                                    # ore dei rapportini: uscita alla data del rapportino
            out[g]["mesi"][d[:7]][2] += v
            continue
        cli = tipo_cs == cli_t
        normale = dare if cli else avere                            # segno «normale» della rata: credito verso cliente / debito verso fornitore
        p = partite[(pid, tipo_cs, g)]                             # più varianti della stessa commessa: quote sommate
        p["cli"], p["g"] = cli, g
        if tipo == rata_t:
            p["rate"].append((d, v if segno == normale else -v))
        elif tipo == chi_t:
            w = v if segno != normale else -v
            p["chiuso"] += w
            out[g]["mesi"][d[:7]][0 if cli else 1] += w            # incasso / pagamento avvenuto
    for p in partite.values():
        res = round(sum(v for _, v in p["rate"]) - p["chiuso"], 2)
        if abs(res) < 0.01:
            continue
        o, col = out[p["g"]], 3 if p["cli"] else 4
        if res < 0:                                                 # chiuso più del dovuto (abbuoni, note di credito): nel mese corrente
            o["mesi"][mese_oggi][col] += res
            continue
        coperto = p["chiuso"]
        for d, v in sorted(p["rate"]):                              # il residuo va sulle ultime rate non coperte
            quota = max(0.0, min(v, v - coperto)) if v > 0 else 0.0
            coperto = max(0.0, coperto - v)
            if quota <= 0.005:
                continue
            if d[:7] < mese_oggi or d < oggi.isoformat():
                o["scaduto_clienti" if p["cli"] else "scaduto_fornitori"] += quota
            o["mesi"][max(d[:7], mese_oggi)][col] += quota
    risultato = {}
    for g, o in out.items():
        mesi = {k: [round(x, 2) for x in v] for k, v in sorted(o["mesi"].items()) if any(abs(x) >= 0.005 for x in v)}
        tot = [round(sum(v[i] for v in mesi.values()), 2) for i in range(5)]
        risultato[g] = dict(mesi=mesi, incassi=tot[0], pagamenti_fornitori=tot[1], personale=tot[2],
                            incassi_previsti=tot[3], pagamenti_previsti=tot[4], saldo=round(tot[0] - tot[1] - tot[2], 2),
                            saldo_previsto=round(tot[0] - tot[1] - tot[2] + tot[3] - tot[4], 2),
                            scaduto_clienti=round(o["scaduto_clienti"], 2), scaduto_fornitori=round(o["scaduto_fornitori"], 2),
                            date_errate=o["date_errate"])
    return risultato


def fatturato_tipologie(raw, cfg, commesse, oggi=None):
    """Fatturato (ricavi del riepilogo di Mago: fatture + acconti − note di credito) per mese di competenza e tipologia,
    su TUTTE le commesse, diviso in: [nel perimetro della dashboard, in economia (SM/SL/SF), altre (ex capi, sospese…)].
    Escluse le commesse interne. Tipologia = gruppo commessa di Mago della commessa principale (per l'economia: della commessa stessa)."""
    oggi = oggi or date.today()
    s = cfg["sql"]
    pref = tuple(cfg["prefissi_economia"])
    interni = set(cfg.get("clienti_interni_codici", []))
    ric_t, nc_t, acc_t = s["doc_ricavi_fatture"], s["doc_ricavi_note_credito"], s.get("doc_ricavi_acconti")
    p_dal, p_al = s["periodo_dal"], oggi.year * 100 + oggi.month
    tip, cli = {}, {}
    for job, descr, c, cre, dele, st, dis, jt, padre, *resto in raw["commesse"]:
        if job:
            tip[job] = (resto[0] or "").strip() if resto else ""
            cli[job] = (c or "").strip()
    perimetro = {c["codice"] for c in commesse}
    mesi, fuori = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0.0])), 0
    for job, y, m, dt, costi, ricavi in raw["costi_ricavi"]:
        if not job or dt not in (ric_t, nc_t, acc_t):
            continue
        v = _f(ricavi) * (-1.0 if dt == nc_t else 1.0)
        if not v:
            continue
        per = int(y) * 100 + int(m)
        if per < p_dal or per > p_al:
            fuori += 1
            continue
        econ = job.startswith(pref)
        princ = job if econ else job[:5]
        if cli.get(princ, cli.get(job, "")) in interni:
            continue
        t = (tip.get(job) if econ else tip.get(princ)) or tip.get(job) or ""
        seg = 1 if econ else (0 if job[:5] in perimetro else 2)
        mesi[f"{int(y):04d}-{int(m):02d}"][t or "(senza tipologia)"][seg] += v
    return dict(mesi={k: {t: [round(x, 2) for x in v] for t, v in sorted(d.items())} for k, d in sorted(mesi.items())},
                nomi=nomi_tipologie(raw, s), righe_periodo_errato=fuori,
                colonne=["perimetro", "economia", "altre"])


def _norm_nome(s):
    """Maiuscolo, senza accenti né apostrofi: «Dessì», «DESSI'» e «DESSI» coincidono."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return s.upper().replace("'", "").strip()


def costruisci(raw, cfg, override=None, oggi=None):
    override = override or {}
    oggi = oggi or date.today()
    s = cfg["sql"]
    pref = tuple(cfg["prefissi_economia"])
    attivi = [_norm_nome(a) for a in cfg["perimetro"]["capi_attivi"]]
    interni = set(cfg.get("clienti_interni_codici", []))
    stati = s["stati"]
    ric_t, nc_t = s["doc_ricavi_fatture"], s["doc_ricavi_note_credito"]
    acc_t = s.get("doc_ricavi_acconti")
    p_dal, p_al = s["periodo_dal"], oggi.year * 100 + oggi.month
    costi_da_doc = s.get("costi_da", "documenti") == "documenti"
    soglia = cfg["soglia_da_chiudere_euro"]
    nome_stato = lambda cod: stati.get(str(cod), f"Sconosciuto({cod})")

    clienti = {str(a).strip(): b for a, b in raw["clienti"]}
    manager = {j: (m or "").strip() for j, m in raw["responsabili"]}
    storico = defaultdict(list)
    for j, line, st, d in raw["storico"]:
        storico[j].append((int(line or 0), nome_stato(st), _data(d)))

    gruppo = lambda cod: cod[:5]
    # movimenti economici per commessa (ogni riga = job, anno, mese, tipo documento)
    mov_job = defaultdict(lambda: dict(costi=0.0, ricavi=0.0, righe=0))
    of_job = defaultdict(float)
    for job, imp in raw.get("ordini_fornitore_aperti", []):
        if job:
            of_job[job] += _f(imp)
    mensile = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))        # gruppo -> 'aaaa-mm' -> [ricavi, costi]
    errate = defaultdict(lambda: dict(righe=0, costi=0.0))
    ultimo_per = {}
    tipo_g = defaultdict(lambda: defaultdict(float))      # gruppo -> tipologia di costo -> importo
    ore_g = defaultdict(float)
    avvisi = []

    def periodo(g, data, costo):
        """(anno, mese) valido; date vuote o impossibili restano nei totali, sono segnalate e vanno al mese valido più vicino."""
        try:
            per = int(data[:4]) * 100 + int(data[5:7]) if data else 0
        except ValueError:
            per = 0
        if per < p_dal or per > p_al:
            errate[g]["righe"] += 1
            errate[g]["costi"] += costo
            per = p_dal if per < p_dal else p_al
        return per // 100, per % 100

    for job, y, m, dt, costi, ricavi in raw["costi_ricavi"]:
        if not job or job.startswith(pref):
            continue
        g = gruppo(job)
        per = int(y) * 100 + int(m)
        if per < p_dal or per > p_al:
            # questi movimenti restano nei totali, ma vengono segnalati
            # e, per la serie mensile, attribuiti al mese valido più vicino
            if not costi_da_doc:
                errate[g]["righe"] += 1
                errate[g]["costi"] += _f(costi)
            per = p_dal if per < p_dal else p_al
            y, m = per // 100, per % 100
        segno = 1.0 if dt in (ric_t, acc_t) else (-1.0 if dt == nc_t else 0.0)
        ric = segno * _f(ricavi)
        mj = mov_job[job]
        mj["ricavi"] += ric; mj["righe"] += 1
        if not costi_da_doc:
            mj["costi"] += _f(costi)
        mm = mensile[g][f"{int(y):04d}-{int(m):02d}"]
        mm[0] += ric
        if not costi_da_doc:
            mm[1] += _f(costi)
        ultimo_per[g] = max(ultimo_per.get(g, 0), per)

    if costi_da_doc:
        azioni_ok = {s.get("azione_somma", 6291457): 1.0, s.get("azione_sottrae", 6291458): -1.0, 16842752: 1.0}   # 16842752: righe spesa dei rapportini (come la Cronostoria)
        for job, dtd, tipo, azione, imp in raw["costi_documenti"]:
            if not job or job.startswith(pref):
                continue
            if azione not in azioni_ok:
                avvisi.append(f"azione {azione} sconosciuta sul tipo documento {tipo}: contata come somma")
            v = azioni_ok.get(azione, 1.0) * _f(imp)
            if tipo == 6684703:      # reso da cliente: come la Cronostoria, si toglie dai costi
                v = -abs(v)
            g = gruppo(job)
            y, m = periodo(g, _data(dtd), v)
            mov_job[job]["costi"] += v
            mensile[g][f"{y:04d}-{m:02d}"][1] += v
            tipo_g[g][TIPI_COSTO.get(tipo, f"tipo {tipo}")] += v
        for job, dtr, v, ore in raw["costi_rapportini"]:
            if not job or job.startswith(pref):
                continue
            g = gruppo(job)
            y, m = periodo(g, _data(dtr), _f(v))
            mov_job[job]["costi"] += _f(v)
            mensile[g][f"{y:04d}-{m:02d}"][1] += _f(v)
            tipo_g[g]["Ore dei rapportini"] += _f(v)
            ore_g[g] += _f(ore)

    fatt_g = defaultdict(list)
    for job, dtf, nr, tipo, imp in raw.get("fatture_emesse", []):
        if not job or job.startswith(pref):
            continue
        v = _f(imp)
        v = -abs(v) if tipo == 6684678 else v                      # le note di credito si mostrano in negativo
        fatt_g[gruppo(job)].append([_data(dtf), str(nr or "").strip(), TIPI_FATTURA.get(tipo, str(tipo)), round(v, 2)])

    inc_g = _incassi_per_gruppo(raw, s, oggi, pref, gruppo)
    cf_g = _cash_flow_per_gruppo(raw, s, oggi, pref, gruppo)
    nomi_tip = nomi_tipologie(raw, s)
    acc_g, storni_g = defaultdict(list), defaultdict(float)
    for job, dtf, nr, imp in raw.get("acconti", []):
        if job and not job.startswith(pref):
            r = [_data(dtf), str(nr or "").strip(), "Fattura di acconto", round(_f(imp), 2)]
            acc_g[gruppo(job)].append(r); fatt_g[gruppo(job)].append(r)
    for job, imp in raw.get("storni_acconto", []):
        if job and not job.startswith(pref):
            storni_g[gruppo(job)] += abs(_f(imp))

    ord_g = defaultdict(lambda: dict(ordine=0.0, righe=0, consegna=None, data=None))
    for job, tot, cons, dord, n in raw["ordini"]:
        if not job or job.startswith(pref):
            continue
        o = ord_g[gruppo(job)]
        o["ordine"] += _f(tot); o["righe"] += int(n or 0)
        for k, v in (("consegna", _data(cons)), ("data", _data(dord))):
            if v and (o[k] is None or v > o[k]):
                o[k] = v
    fat_ord = defaultdict(float)
    for job, tot in raw["fatt_ordini"]:
        if job and not job.startswith(pref):
            fat_ord[gruppo(job)] += _f(tot)

    jobs_g = defaultdict(list)
    for job, descr, cli, cre, dele, st, dis, jt, padre, *resto in raw["commesse"]:
        if not job or job.startswith(pref):
            continue
        jobs_g[gruppo(job)].append(dict(job=job, descr=descr or "", cli=(cli or "").strip(), creazione=_data(cre),
                                        consegna=_data(dele), stato=nome_stato(st), disabilitata=str(dis) == "1",
                                        tipologia=(resto[0] or "").strip() if resto else ""))

    commesse, escluse = [], dict(interne=[], sospese=[], capi_non_attivi=[], chiuse_senza_movimenti=[], capo_sconosciuto=[])
    for g in sorted(jobs_g):
        jobs = jobs_g[g]
        base = next((j for j in jobs if j["job"] == g), jobs[0])
        movimentati = [j for j in jobs if j["job"] in mov_job]
        rilevanti = movimentati + ([base] if base not in movimentati else []) if movimentati else jobs
        ha_mov = bool(movimentati)

        if base["cli"] in interni:
            escluse["interne"].append(g); continue
        nomi_sta = [j["stato"] for j in rilevanti]
        # sospese = lavori mai fatti: fuori dalla dashboard se la principale è sospesa e nessun'altra riga è attiva
        # (anche con qualche movimento), oppure se senza movimenti ci sono solo righe sospese o chiuse
        principale_sospesa = base["stato"] == "Sospesa" and all(
            j["stato"] in ("Chiusa", "Sospesa") or j["disabilitata"] for j in jobs)
        if principale_sospesa or (not ha_mov and any(n == "Sospesa" for n in nomi_sta)
                                  and all(n in ("Chiusa", "Sospesa") for n in nomi_sta)):
            escluse["sospese"].append(g); continue
        cod_resp = manager.get(base["job"]) or next((manager.get(j["job"]) for j in jobs if manager.get(j["job"])), "")
        capo = s["responsabili"].get(cod_resp, cod_resp) or "(non assegnato)"
        if cod_resp and cod_resp not in s["responsabili"] and re.fullmatch(r"[A-Z]\d{4}", cod_resp) \
                and any(j["stato"] != "Chiusa" and not j["disabilitata"] for j in rilevanti) \
                and (base["creazione"] or "") >= f"{oggi.year - 2}-01-01":
            # commessa APERTA e recente il cui responsabile in Mago è un codice operatore che non è nell'elenco di config/soglie.json (sql.responsabili):
            # senza avviso sparirebbe dalla dashboard (le vecchie commesse di ex capi restano escluse in silenzio, come prima)
            escluse["capo_sconosciuto"].append(f"{g}|{cod_resp}"); continue
        if capo != "(non assegnato)" and not any(a in _norm_nome(capo) for a in attivi):
            escluse["capi_non_attivi"].append(g); continue

        # una riga disabilitata in Mago non tiene aperta la commessa (es. S1120RB sospesa e disabilitata)
        aperta_prima = any(j["stato"] != "Chiusa" and not j["disabilitata"] for j in rilevanti)
        if not aperta_prima and not ha_mov and g not in ord_g:      # chiusa, mai usata: non interessa alla dashboard
            escluse["chiuse_senza_movimenti"].append(g); continue
        costi = round(sum(mov_job[j["job"]]["costi"] for j in jobs if j["job"] in mov_job), 2)
        ricavi = round(sum(mov_job[j["job"]]["ricavi"] for j in jobs if j["job"] in mov_job), 2)
        mlc = round(ricavi - costi, 2)
        aperta = aperta_prima

        # date: apertura dalla commessa base; chiusura = ultimo passaggio a «Chiusa» nello storico stati
        apertura = base["creazione"] or min((j["creazione"] for j in jobs if j["creazione"]), default=None)
        chiusura, origine = None, None
        if not aperta:
            def ultima_chiusura(j):
                d = [x[2] for x in storico.get(j["job"], []) if x[1] == "Chiusa" and x[2]]
                return max(d) if d else None
            chiusura = ultima_chiusura(base) or max((c for c in (ultima_chiusura(j) for j in jobs) if c), default=None)
            origine = "storico stati" if chiusura else None

        o = ord_g.get(g)
        fm = {k: round(v[0], 2) for k, v in sorted(mensile[g].items()) if v[0]} if g in mensile else {}
        c = dict(
            codice=g, descrizione=base["descr"] or jobs[0]["descr"], capo=capo, capi=[capo],
            cliente=clienti.get(base["cli"], base["cli"]), apertura=apertura, chiusura=chiusura,
            chiusura_origine=origine, chiusura_stimata=None,
            stato="Aperta" if aperta else "Chiusa", n_righe=len(jobs),
            ricavi=ricavi, costi=costi, mlc=mlc, mlc_pct=round(mlc / ricavi * 100, 2) if ricavi else None,
            fatturato=ricavi, scostamento=0.0, ordine=None, residuo=None,
            da_chiudere=False, in_avvio=(aperta and ricavi == 0 and costi == 0), anomalie=[],
            ultima_attivita=(o["consegna"] or o["data"]) if o else None,
            fm=fm, fm_fonte="riepilogo", ordine_totale_sql=round(o["ordine"], 2) if o else 0.0,
            fatt_ordini_sql=round(fat_ord.get(g, 0.0), 2),
        )
        # ordini a fornitore aperti e ricarico, come la Cronostoria (ricarico = (ricavi - costi) / costi)
        c["ordini_fornitore_aperti"] = round(sum(of_job.get(j["job"], 0.0) for j in jobs), 2)
        c["costi_previsti"] = round(costi + c["ordini_fornitore_aperti"], 2)
        c["ricarico_pct"] = round(mlc / costi * 100, 2) if costi > 0 else None
        c["ricarico_previsto_pct"] = round((ricavi - c["costi_previsti"]) / c["costi_previsti"] * 100, 2) if c["costi_previsti"] > 0 else None
        acconti = sorted(acc_g.get(g, []), key=lambda r: (r[0] or "", r[1]))
        da_stornare = round(max(0.0, sum(r[3] for r in acconti) - storni_g.get(g, 0.0)), 2) if acconti else 0.0
        c["acconti"], c["acconti_da_stornare"] = acconti, da_stornare
        c["cash_flow"] = cf_g.get(g)
        tip_nomi = nomi_tip
        c["tipologia"] = base.get("tipologia", "")                 # gruppo commessa di Mago (MA_Jobs.GroupCode) della principale
        c["tipologia_descr"] = tip_nomi.get(c["tipologia"], c["tipologia"])
        c["tipologie_varianti"] = sorted({j["tipologia"] for j in jobs if j["job"] != base["job"] and j.get("tipologia")})
        # righe collegate alla principale (varianti, riparazioni…): cifre proprie, per mostrarle o nasconderle nella vista del capo
        c["varianti"] = [dict(codice=j["job"], descrizione=j["descr"], stato="Disabilitata" if j["disabilitata"] else j["stato"],
                              apertura=j["creazione"],
                              ricavi=round(mov_job[j["job"]]["ricavi"], 2) if j["job"] in mov_job else 0.0,
                              costi=round(mov_job[j["job"]]["costi"], 2) if j["job"] in mov_job else 0.0)
                         for j in sorted(jobs, key=lambda x: x["job"])
                         if j["job"] != base["job"] and (j["job"] in mov_job or not j["disabilitata"])]
        fi = sorted(inc_g.get(g, []), key=lambda r: (r["data"] or "", r["nr"]))
        c["fatture_incassi"] = fi
        c["incassato"] = round(sum(r["incassato"] for r in fi), 2)
        c["da_incassare"] = round(sum(r["residuo"] for r in fi), 2)
        c["scaduto"] = round(sum(r["scaduto"] for r in fi), 2)
        c["fatture_scadute"] = sum(1 for r in fi if r["scaduto"] > 0.005)
        c["ritardo_max"] = max((r["giorni_ritardo"] for r in fi if r["scaduto"] > 0.005), default=0)
        if aperta:
            ordine = round(o["ordine"], 2) if o else 0.0
            # Fatturato = ricavi netti di Mago (fatture + acconti - note di credito): un solo numero, uguale alla Cronostoria.
            # Prima si usava solo il fatturato collegato agli ordini: una fattura rifatta dopo una nota di credito, se non
            # richiama l'ordine, spariva e il residuo risultava falso (es. S1878).
            res = round(ordine - c["ricavi"], 2)
            c["fatt_non_collegato"] = round(c["ricavi"] - fat_ord.get(g, 0.0) - sum(r[3] for r in acconti), 2) if acconti else round(c["ricavi"] - fat_ord.get(g, 0.0), 2)
            if o and abs(res) <= soglia:
                c["da_chiudere"] = True                      # ordine = fatturato: ordine e residuo restano VUOTI
            else:
                c["ordine"], c["residuo"] = ordine, res
            if not o:
                c["anomalie"].append("aperta_senza_ordini")
            if res < -soglia:
                c["anomalie"].append("fatturato_oltre_ordini")
        if not aperta and da_stornare > soglia:
            c["anomalie"].append("acconto_non_stornato")         # commessa chiusa ma acconto mai stornato in una fattura finale
        if not aperta and not chiusura:
            c["anomalie"].append("chiusa_senza_data")
        if ricavi and costi / ricavi > 1:
            c["anomalie"].append("in_perdita")
        c["costi_tipo"] = {k: round(v, 2) for k, v in sorted(tipo_g[g].items(), key=lambda kv: -abs(kv[1])) if abs(v) >= 0.005} if costi_da_doc else {}
        c["ore_lavorate"] = round(ore_g.get(g, 0.0), 2)
        c["fm_costi"] = {k: round(v[1], 2) for k, v in sorted(mensile[g].items()) if v[1]} if (costi_da_doc and g in mensile) else {}
        fe = sorted(fatt_g.get(g, []), key=lambda r: (r[0] or "", r[1]))
        c["fatture_emesse"] = fe
        c["fatture_emesse_totale"] = round(sum(r[3] for r in fe), 2)
        if errate.get(g):
            c["anomalie"].append("documenti_data_errata")
            c["data_errata"] = dict(righe=errate[g]["righe"], costi=round(errate[g]["costi"], 2))
        ov = override.get(g, {})
        c["dato_da_verificare"] = bool(ov.get("dato_da_verificare"))
        c["note"] = ov.get("nota", "")
        if c["dato_da_verificare"]:
            c["anomalie"].append("dato_da_verificare")
        commesse.append(c)
    return commesse, escluse


# ---------------------------------------------------------------- controllo con i valori noti
def verifica(commesse, attesi, tol=0.05):
    """Confronto con i valori di riferimento. Commesse CHIUSE: confronto rigido (una differenza è un'anomalia).
    Commesse APERTE: i valori cambiano con i nuovi documenti in Mago, quindi una differenza non è un errore:
    il riferimento segue Mago (aggiornato=True; il file locale viene riscritto da aggiorna_riferimenti)."""
    per = {c["codice"]: c for c in commesse}
    campo = dict(costi="costi", ricavi="ricavi", ordine_totale="ordine_totale_sql", fatt_ordini="fatt_ordini_sql")
    out = []
    for cod, vals in attesi.items():
        if cod.startswith("_"):
            continue
        c = per.get(cod)
        for k, atteso in vals.items():
            ottenuto = c[campo[k]] if c else None
            uguale = ottenuto is not None and abs(ottenuto - atteso) <= tol
            segue = bool(c) and c["stato"] == "Aperta" and ottenuto is not None and not uguale
            out.append(dict(commessa=cod, voce=k, atteso=atteso, ottenuto=ottenuto, ok=uguale or segue, aggiornato=segue))
    return out


def aggiorna_riferimenti(percorso, attesi, ver, quando):
    """Riscrive il file locale dei valori di riferimento con i valori di Mago delle commesse aperte cambiate."""
    cambi = [v for v in ver if v.get("aggiornato")]
    if not cambi:
        return 0
    for v in cambi:
        attesi[v["commessa"]][v["voce"]] = round(v["ottenuto"], 2)
    storico = attesi.setdefault("_aggiornamenti_automatici", [])
    storico.extend(f"{quando[:16]} {v['commessa']} {v['voce']}: {v['atteso']:.2f} -> {v['ottenuto']:.2f} (commessa aperta, da Mago)" for v in cambi)
    attesi["_aggiornamenti_automatici"] = storico[-100:]
    tmp = Path(percorso).with_suffix(".tmp")
    tmp.write_text(json.dumps(attesi, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(percorso)
    return len(cambi)
