"""Estrazione da Mago4 (SQL Server) in SOLA LETTURA per SICIET CashFlow Aziendale.

Legge: scadenze aperte di clienti e fornitori (partite), movimenti finanziari previsionali inseriti a mano nel modulo
Analisi finanziaria (AN_PureForecastFE*), banche aziendali e saldi contabili dei conti di liquidità (mastrini).
Non scrive nulla: la procedura di Mago «Generazione movimenti previsionali» (che aggiorna AN_InstallmentDateUpdated
e AN_Bank) NON serve: attualizzazione e banca si calcolano qui, in memoria.
La connessione è quella di SICIET Commesse (stessa configurazione, password nel Portachiavi)."""
import json
import sys
from datetime import date, datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
COMMESSE = RADICE.parent / "dashboard-commesse"
sys.path.insert(0, str(COMMESSE))
from pipeline import sorgente_sql  # noqa: E402  (connessione e controllo «solo SELECT»)

Q = {
    # rate e chiusure delle partite non saldate di clienti e fornitori
    "partite": ("SELECT d.PymtSchedId, d.InstallmentNo, d.InstallmentType, d.DebitCreditSign, d.InstallmentDate, "
                "d.AN_InstallmentDateFP, d.Amount, d.PaymentTerm, d.AN_SolvencyLevel, d.AN_Bank, d.PresentationBank, "
                "p.CustSuppType, p.CustSupp, p.DocNo, p.DocumentDate, p.CreditNote "
                "FROM MA_PyblsRcvblsDetails d JOIN MA_PyblsRcvbls p ON p.PymtSchedId = d.PymtSchedId "
                "WHERE p.Settled = '0' AND p.CustSuppType IN (?, ?)"),
    # RiBa dei clienti già presentate (partita chiusa in Mago) ma non ancora scadute: l'incasso arriva alla scadenza
    "riba_presentate": ("SELECT r.PymtSchedId, r.InstallmentNo, r.InstallmentDate, r.Amount, r.AN_SolvencyLevel, r.AN_Bank, r.PresentationBank, "
                        "p.CustSupp, p.DocNo, p.DocumentDate FROM MA_PyblsRcvblsDetails r JOIN MA_PyblsRcvbls p ON p.PymtSchedId = r.PymtSchedId "
                        "WHERE p.CustSuppType = ? AND p.Settled = '1' AND r.InstallmentType = ? AND r.PaymentTerm = ? AND r.InstallmentDate >= ?"),
    "doc_vendita": ("SELECT h.PymtSchedId, h.Job, h.CompanyBank FROM MA_SaleDoc h "
                    "JOIN MA_PyblsRcvbls p ON p.PymtSchedId = h.PymtSchedId WHERE h.PymtSchedId <> 0 AND p.Settled = '0'"),
    "doc_acquisto": ("SELECT h.PymtSchedId, h.Job, h.CompanyBank FROM MA_PurchaseDoc h "
                     "JOIN MA_PyblsRcvbls p ON p.PymtSchedId = h.PymtSchedId WHERE h.PymtSchedId <> 0 AND p.Settled = '0'"),
    "anagrafiche": "SELECT CustSuppType, CustSupp, CompanyName, CompanyBank FROM MA_CustSupp WHERE CustSuppType IN (?, ?)",
    "banche": "SELECT Bank, Description, Account, Disabled FROM MA_Banks WHERE IsACompanyBank = '1'",
    # movimenti finanziari previsionali inseriti a mano (stipendi, F24, imposte, finanziamenti, saldi banca…), non saldati
    "manuali": ("SELECT f.FEId, f.Description, f.TypeFE, d.Line, d.ExpectedDeliveryDate, d.Amount, d.Bank, d.SolvencyLevel, "
                "d.Notes, d.CustSuppType, d.CustSupp, d.Job, d.DocNo "
                "FROM AN_PureForecastFEDetails d JOIN AN_PureForecastFE f ON f.FEId = d.FEId "
                "WHERE f.Disable = '0' AND d.Settled = '0'"),
    "piano_conti": "SELECT Account, Description, Disabled FROM MA_ChartOfAccounts",
    # saldi contabili (mastrini) dei conti di liquidità: somma dare − avere di tutta la prima nota
    "saldi_conti": ("SELECT Account, SUM(CASE WHEN DebitCreditSign = ? THEN Amount ELSE -Amount END), MAX(PostingDate), COUNT(*) "
                    "FROM MA_JournalEntriesGLDetail WHERE {filtro} GROUP BY Account"),
}


def _d(x):
    """datetime/str -> 'aaaa-mm-gg' (None per le date vuote di Mago, 31/12/1799)."""
    if x is None:
        return None
    s = x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else str(x)[:10]
    return None if s < "1900-01-01" else s


def _f(x):
    return float(x) if x is not None else 0.0


def _sel(conn, nome, params=(), filtro=None):
    sql = Q[nome].format(filtro=filtro) if filtro else Q[nome]
    sorgente_sql.Q["_cashflow"] = sql            # stesso controllo «solo SELECT» della pipeline delle commesse
    return sorgente_sql._select(conn, "_cashflow", params)


def leggi(conn, cfg):
    s, c = cfg["mago"], cfg["mago"]
    cli, forn = s["tipo_cliente"], s["tipo_fornitore"]
    pref = cfg.get("prefissi_conti_liquidita", ["0201", "0202"])
    conti_extra = sorted({a for b in cfg.get("conti_banche_predefiniti", {}).values() for a in b})
    filtro = " OR ".join([f"Account LIKE '{p}%'" for p in pref if p.isalnum()] +
                         [f"Account = '{a}'" for a in conti_extra if a.isalnum()]) or "1 = 0"
    return dict(
        partite=_sel(conn, "partite", (cli, forn)),
        riba_presentate=_sel(conn, "riba_presentate", (cli, s["tipo_rata"], s["pagamento_riba"], date.today().isoformat())),
        doc_vendita=_sel(conn, "doc_vendita"),
        doc_acquisto=_sel(conn, "doc_acquisto"),
        anagrafiche=_sel(conn, "anagrafiche", (cli, forn)),
        banche=_sel(conn, "banche"),
        manuali=_sel(conn, "manuali"),
        piano_conti=_sel(conn, "piano_conti"),
        saldi_conti=_sel(conn, "saldi_conti", (c["segno_dare"],), filtro=filtro),
    )


def costruisci(raw, cfg, oggi=None):
    """Dati grezzi -> elenco di movimenti (scadenze aperte e previsionali manuali), banche, conti con saldo."""
    oggi = oggi or date.today()
    s = cfg["mago"]
    cli, rata_t, chi_t, dare = s["tipo_cliente"], s["tipo_rata"], s["tipo_chiusura"], s["segno_dare"]
    pagamenti = {int(k): v for k, v in s["pagamenti"].items()}
    solv = {int(k): v for k, v in s["solvibilita"].items()}
    entrata_t = s["tipo_entrata"]

    nomi = {(t, (cs or "").strip()): (n or "").strip() for t, cs, n, b in raw["anagrafiche"]}
    banca_anag = {(t, (cs or "").strip()): (b or "").strip() for t, cs, n, b in raw["anagrafiche"]}
    doc = {}
    for pid, job, banca in list(raw["doc_vendita"]) + list(raw["doc_acquisto"]):
        doc.setdefault(pid, ((job or "").strip(), (banca or "").strip()))

    # partite: residuo aperto distribuito sulle rate (le prime vengono coperte per prime dai pagamenti parziali)
    riba, o_s = s.get("pagamento_riba"), oggi.isoformat()
    rata_info = {(pid, int(nr or 0)): (_d(data), int(pag or 0)) for (pid, nr, tipo, segno, data, data_fp, imp, pag, *_r) in raw["partite"] if tipo == rata_t}
    partite = {}
    for (pid, nr, tipo, segno, data, data_fp, imp, pag, solv_l, an_bank, pres_bank,
         t_cs, cs, docno, docdata, nc) in raw["partite"]:
        p = partite.setdefault(pid, dict(rate=[], chiuso=0.0, cs_tipo=t_cs, cs=(cs or "").strip(),
                                         doc=(docno or "").strip(), data_doc=_d(docdata), nc=str(nc) == "1"))
        v = _f(imp) * (1.0 if segno == dare else -1.0)
        if tipo == rata_t:
            forzata = _d(data_fp)
            p["rate"].append(dict(nr=int(nr or 0), data=forzata or _d(data), data_originale=_d(data), forzata=bool(forzata),
                                  v=v, pag=pagamenti.get(int(pag or 0), ""), solv=solv.get(int(solv_l or 0), ""),
                                  banca=(an_bank or "").strip() or (pres_bank or "").strip()))
        elif tipo == chi_t:
            sc, pt = rata_info.get((pid, int(nr or 0)), (None, None))
            if t_cs == cli and riba and pt == riba and sc and sc > o_s:
                continue                                   # RiBa presentata ma non ancora scaduta: incasso alla scadenza
            p["chiuso"] += v
    movimenti = []
    for pid, p in partite.items():
        if not p["rate"]:
            continue
        cliente = p["cs_tipo"] == cli
        direz = 1.0 if cliente else -1.0                          # credito verso cliente (+) / debito verso fornitore (−)
        residuo = sum(r["v"] for r in p["rate"]) + p["chiuso"]
        if abs(residuo) < 0.01:
            continue
        job, banca_doc = doc.get(pid, ("", ""))
        banca_def = banca_doc or banca_anag.get((p["cs_tipo"], p["cs"]), "")
        pagato = max(0.0, -p["chiuso"] * direz)
        rate = sorted(p["rate"], key=lambda r: (r["data"] or "9999", r["nr"]))
        pezzi = []
        if sum(r["v"] for r in rate) * direz <= 0:              # nota di credito o partita anomala: residuo sull'ultima rata
            pezzi = [(rate[-1], residuo)]
        else:
            for r in rate:
                m = r["v"] * direz
                q = min(m, max(0.0, m - pagato)) if m > 0 else 0.0
                pagato = max(0.0, pagato - max(m, 0.0))
                if q > 0.005:
                    pezzi.append((r, q * direz))
        for r, q in pezzi:
            movimenti.append(dict(
                fonte="partita", tipo="cliente" if cliente else "fornitore", id=f"P{pid}-{r['nr']}",
                cs=p["cs"], nome=nomi.get((p["cs_tipo"], p["cs"]), p["cs"]), doc=p["doc"], data_doc=p["data_doc"],
                nota_credito=p["nc"], data=r["data"], data_originale=r["data_originale"], forzata=r["forzata"],
                importo=round(q, 2), banca=r["banca"] or banca_def, pagamento=r["pag"], solvibilita=r["solv"], commessa=job))

    for pid, nr, data, imp, solv_l, an_bank, pres_bank, cs, docno, docdata in raw.get("riba_presentate", []):
        job, banca_doc = doc.get(pid, ("", ""))
        movimenti.append(dict(
            fonte="riba_presentata", tipo="cliente", id=f"R{pid}-{nr}", cs=(cs or "").strip(), nome=nomi.get((cli, (cs or "").strip()), (cs or "").strip()),
            doc=(docno or "").strip(), data_doc=_d(docdata), nota_credito=False, data=_d(data), data_originale=_d(data), forzata=False,
            importo=round(_f(imp), 2), banca=(pres_bank or "").strip() or (an_bank or "").strip() or banca_doc,
            pagamento="Ricevuta bancaria (presentata)", solvibilita=solv.get(int(solv_l or 0), ""), commessa=job))

    for fid, descr, tipo, riga, data, imp, banca, solv_l, note, t_cs, cs, job, docno in raw["manuali"]:
        v = _f(imp) * (1.0 if tipo == entrata_t else -1.0)
        if abs(v) < 0.005:
            continue
        movimenti.append(dict(
            fonte="manuale", tipo="manuale", id=f"M{fid}-{riga}", categoria_mago=(descr or "").strip(),
            nome=(descr or "").strip(), descrizione=(note or "").strip(), doc=(docno or "").strip(), data=_d(data),
            importo=round(v, 2), banca=(banca or "").strip(), solvibilita=solv.get(int(solv_l or 0), ""),
            commessa=(job or "").strip(), saldo_banca=(descr or "").strip().upper().startswith("SALDO BANCA")))

    piano = {(a or "").strip(): ((d or "").strip(), str(dis) == "1") for a, d, dis in raw["piano_conti"]}
    conti = [dict(conto=(a or "").strip(), descrizione=piano.get((a or "").strip(), ("", False))[0],
                  saldo=round(_f(sal), 2), ultima_registrazione=_d(ult), registrazioni=int(n or 0))
             for a, sal, ult, n in raw["saldi_conti"]]
    conti.sort(key=lambda x: x["conto"])
    banche = [dict(banca=(b or "").strip(), descrizione=(d or "").strip(), conto_anagrafica=(a or "").strip(),
                   disattivata=str(dis) == "1") for b, d, a, dis in raw["banche"]]
    banche.sort(key=lambda x: x["banca"])
    return dict(estratto_il=datetime.now().isoformat(timespec="seconds"), oggi=oggi.isoformat(),
                movimenti=movimenti, banche=banche, conti=conti)


def main():
    cfg = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))
    cfg_c = json.loads((COMMESSE / "config/soglie.json").read_text(encoding="utf-8"))
    sql = dict(cfg_c["sql"])
    loc = COMMESSE / "config/sql.json"
    if loc.exists():
        sql.update(json.loads(loc.read_text(encoding="utf-8")))
    conn = sorgente_sql.connetti(sql)
    try:
        raw = leggi(conn, cfg)
    finally:
        conn.close()
    dati = costruisci(raw, cfg)
    out = RADICE / "data/estrazione.json"
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out)
    n_p = sum(1 for m in dati["movimenti"] if m["fonte"] == "partita")
    print(f"Estrazione {dati['estratto_il']}: {n_p} scadenze aperte, {len(dati['movimenti']) - n_p} movimenti manuali, "
          f"{len(dati['conti'])} conti di liquidità -> {out}")


if __name__ == "__main__":
    main()
