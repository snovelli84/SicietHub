"""Estrazione diretta da Mago4 (SQL Server) in SOLA LETTURA.

Legge le tabelle di Mago, applica le regole dell'azienda e produce lo stesso dataset che prima arrivava
dai file esportati. Le query usano solo SELECT (c'è un controllo che rifiuta tutto il resto) e sono scritte in
SQL standard, così si possono provare anche su SQLite nei test.

Regole verificate sui dati reali (Prospetto Margine Economico):
  * ricavi  = IM_JobsCostsRevenuesSummary, tipo documento «fatture» MENO tipo «note di credito»
  * costi   = somma di TotalCosts
  * periodi = dal 2008 al mese corrente (righe con anni impossibili o futuri si escludono e si segnalano)
  * ordine  = TaxableAmount delle righe d'ordine non annullate
  * fatturato su ordini = TaxableAmount delle righe di fattura collegate a un ordine (SaleOrdId <> 0)
"""
import re
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime

Q = {
    "commesse": "SELECT Job, Description, Customer, CreationDate, DeliveryDate, IM_JobStatus, Disabled, JobType, ParentJob FROM MA_Jobs",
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
                        "AND EnumTipoDocumento IN (6684684, 6684685, 6684707, 6684681, 6684706) "
                        "GROUP BY CommessaAcq, DtaDocAcq, EnumTipoDocumento, ActionOnEconomicAnalysis"),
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
    "fatturato_su_ordini": ("SELECT Job, SUM(TaxableAmount) FROM MA_SaleDocDetail "
                            "WHERE SaleOrdId IS NOT NULL AND SaleOrdId <> 0 GROUP BY Job"),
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
              6684681: "DDT (prelievi da magazzino)", 6684706: "Resi a fornitore"}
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
        fatture_emesse=_select(conn, "fatture_emesse"),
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
    """Quanto è aggiornato il riepilogo che il Prospetto (e la dashboard) leggono.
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
def costruisci(raw, cfg, override=None, oggi=None):
    override = override or {}
    oggi = oggi or date.today()
    s = cfg["sql"]
    pref = tuple(cfg["prefissi_economia"])
    attivi = [a.upper().replace("'", "") for a in cfg["perimetro"]["capi_attivi"]]
    interni = set(cfg.get("clienti_interni_codici", []))
    stati = s["stati"]
    ric_t, nc_t = s["doc_ricavi_fatture"], s["doc_ricavi_note_credito"]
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
    mensile = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))        # gruppo -> 'aaaa-mm' -> [ricavi, costi]
    errate = defaultdict(lambda: dict(righe=0, costi=0.0))
    ultimo_per = {}
    tipo_g = defaultdict(lambda: defaultdict(float))      # gruppo -> tipologia di costo -> importo
    ore_g = defaultdict(float)
    riep_job = defaultdict(float)                 # costi del riepilogo di Mago (Prospetto): controllo incrociato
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
        riep_job[job] += _f(costi)
        if per < p_dal or per > p_al:
            # il Prospetto include anche questi movimenti: restano nei totali, ma vengono segnalati
            # e, per la serie mensile, attribuiti al mese valido più vicino
            if not costi_da_doc:
                errate[g]["righe"] += 1
                errate[g]["costi"] += _f(costi)
            per = p_dal if per < p_dal else p_al
            y, m = per // 100, per % 100
        segno = 1.0 if dt == ric_t else (-1.0 if dt == nc_t else 0.0)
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
        azioni_ok = {s.get("azione_somma", 6291457): 1.0, s.get("azione_sottrae", 6291458): -1.0}
        for job, dtd, tipo, azione, imp in raw["costi_documenti"]:
            if not job or job.startswith(pref):
                continue
            if azione not in azioni_ok:
                avvisi.append(f"azione {azione} sconosciuta sul tipo documento {tipo}: contata come somma")
            v = azioni_ok.get(azione, 1.0) * _f(imp)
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

    soglia_costi, soglia_pct = s.get("soglia_costi_euro", 500), s.get("soglia_costi_pct", 5)

    fatt_g = defaultdict(list)
    for job, dtf, nr, tipo, imp in raw.get("fatture_emesse", []):
        if not job or job.startswith(pref):
            continue
        v = _f(imp)
        v = -abs(v) if tipo == 6684678 else v                      # le note di credito si mostrano in negativo
        fatt_g[gruppo(job)].append([_data(dtf), str(nr or "").strip(), TIPI_FATTURA.get(tipo, str(tipo)), round(v, 2)])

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
    for job, descr, cli, cre, dele, st, dis, jt, padre in raw["commesse"]:
        if not job or job.startswith(pref):
            continue
        jobs_g[gruppo(job)].append(dict(job=job, descr=descr or "", cli=(cli or "").strip(), creazione=_data(cre),
                                        consegna=_data(dele), stato=nome_stato(st), disabilitata=str(dis) == "1"))

    commesse, escluse = [], dict(interne=[], sospese=[], capi_non_attivi=[], chiuse_senza_movimenti=[])
    for g in sorted(jobs_g):
        jobs = jobs_g[g]
        base = next((j for j in jobs if j["job"] == g), jobs[0])
        movimentati = [j for j in jobs if j["job"] in mov_job]
        rilevanti = movimentati + ([base] if base not in movimentati else []) if movimentati else jobs
        ha_mov = bool(movimentati)

        if base["cli"] in interni:
            escluse["interne"].append(g); continue
        nomi_sta = [j["stato"] for j in rilevanti]
        if not ha_mov and any(n == "Sospesa" for n in nomi_sta) and all(n in ("Chiusa", "Sospesa") for n in nomi_sta):
            escluse["sospese"].append(g); continue
        cod_resp = manager.get(base["job"]) or next((manager.get(j["job"]) for j in jobs if manager.get(j["job"])), "")
        capo = s["responsabili"].get(cod_resp, cod_resp) or "(non assegnato)"
        if capo != "(non assegnato)" and not any(a in capo.upper().replace("'", "") for a in attivi):
            escluse["capi_non_attivi"].append(g); continue

        aperta_prima = any(n != "Chiusa" for n in nomi_sta)
        if not aperta_prima and not ha_mov and g not in ord_g:      # chiusa, mai usata: non interessa alla dashboard
            escluse["chiuse_senza_movimenti"].append(g); continue
        costi = round(sum(mov_job[j["job"]]["costi"] for j in jobs if j["job"] in mov_job), 2)
        ricavi = round(sum(mov_job[j["job"]]["ricavi"] for j in jobs if j["job"] in mov_job), 2)
        mlc = round(ricavi - costi, 2)
        aperta = any(n != "Chiusa" for n in nomi_sta)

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
        if aperta:
            ordine = round(o["ordine"], 2) if o else 0.0
            res = round(ordine - fat_ord.get(g, 0.0), 2)
            if o and abs(res) <= soglia:
                c["da_chiudere"] = True                      # ordine = fatturato: ordine e residuo restano VUOTI
            else:
                c["ordine"], c["residuo"] = ordine, res
            if not o:
                c["anomalie"].append("aperta_senza_ordini")
            if res < -soglia:
                c["anomalie"].append("fatturato_oltre_ordini")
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
        riep = round(sum(riep_job.get(j["job"], 0.0) for j in jobs), 2)
        c["costi_riepilogo"] = riep
        if costi_da_doc and abs(costi - riep) > max(soglia_costi, soglia_pct / 100 * max(costi, riep)):
            c["anomalie"].append("costi_diversi_dal_prospetto")      # documenti e Prospetto di Mago non coincidono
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
    per = {c["codice"]: c for c in commesse}
    campo = dict(costi="costi", costi_riepilogo="costi_riepilogo", ricavi="ricavi", ordine_totale="ordine_totale_sql", fatt_ordini="fatt_ordini_sql")
    out = []
    for cod, vals in attesi.items():
        if cod.startswith("_"):
            continue
        c = per.get(cod)
        for k, atteso in vals.items():
            ottenuto = c[campo[k]] if c else None
            out.append(dict(commessa=cod, voce=k, atteso=atteso, ottenuto=ottenuto,
                            ok=ottenuto is not None and abs(ottenuto - atteso) <= tol))
    return out
