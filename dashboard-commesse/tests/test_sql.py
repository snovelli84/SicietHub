"""Prova dell'estrattore SQL su un piccolo database SQLite che imita le tabelle di Mago.
(La logica è la stessa che gira su SQL Server: le query sono SQL standard.)"""
import json, sqlite3, sys, unittest
from datetime import date, datetime
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R))
from pipeline import sorgente_sql as S  # noqa: E402

CFG = json.load(open(R / "config/soglie.json", encoding="utf-8"))
RIC, NC = CFG["sql"]["doc_ricavi_fatture"], CFG["sql"]["doc_ricavi_note_credito"]
ACC, DOC_ACC = CFG["sql"]["doc_ricavi_acconti"], CFG["sql"]["doc_vendita_acconto"]
NUOVA, INCORSO, SOSP, CHIUSA = 19595264, 19595265, 19595266, 19595267


def db():
    c = sqlite3.connect(":memory:")
    c.executescript("""
    CREATE TABLE MA_Jobs (Job, Description, Customer, CreationDate, DeliveryDate, IM_JobStatus, Disabled, JobType, ParentJob, GroupCode);
    CREATE TABLE IM_JobsSummary (Job, Manager);
    CREATE TABLE IM_JobsHistoryStates (Job, Line, JobStatus, ChangeStatusDate);
    CREATE TABLE MA_CustSupp (CustSupp, CompanyName, CustSuppType);
    CREATE TABLE IM_JobsCostsRevenuesSummary (Job, PeriodYear, PeriodMonth, DocumentType, TotalCosts, TotalRevenues, ComponentType, TBModified);
    CREATE TABLE IM_WorkingReportsDetails (Job, WorkingReportId, TotalHours, OrdinaryHours, OrdinaryCost, OvertimeHours, OvertimeCost, TravelHours, TravelCost, VacationLeaveHours, VacationLeaveCost, SickLeaveHours, SickLeaveCost, IsOnJobEconomicAnalysis);
    CREATE TABLE IM_WorkingReports (WorkingReportId, WorkingReportDate, TBModified);
    CREATE TABLE Vw_EstrattoContoVariantiFATT (CommessaAcq, DtaDocAcq, EnumTipoDocumento, ActionOnEconomicAnalysis, Annullato, ImponibileAcq, NrDocAcq, Consegnato);
    CREATE TABLE MA_SaleDoc (TBModified, SaleDocId, DocumentType, DocNo, DocumentDate, PymtSchedId);
    CREATE TABLE MA_PyblsRcvbls (PymtSchedId, TotalAmount, Settled, CreditNote);
    CREATE TABLE MA_PyblsRcvblsDetails (PymtSchedId, InstallmentType, InstallmentDate, Amount, InstallmentNo, PaymentTerm);
    CREATE TABLE Vw_MA_PyblsRcvblsDetails (Job, CustSuppType, PymtSchedId, InstallmentType, DebitCreditSign, InstallmentDate, PayableAmountInBaseCurr, Notes, SumTotalAmount, InstallmentNo, PaymentTerm);
    CREATE TABLE MA_SaleOrd (SaleOrdId, OrderDate);
    CREATE TABLE MA_SaleOrdDetails (SaleOrdId, Job, TaxableAmount, ExpectedDeliveryDate, Cancelled);
    CREATE TABLE MA_SaleDocDetail (Job, TaxableAmount, SaleOrdId, SaleDocId, Description);
    """)
    c.execute("INSERT INTO MA_CustSupp VALUES ('00356','RAI SPA',3211264),('00010','S.I.C.I.E.T. srl',3211264),('00356','FORNITORE X',3211265)")
    jobs = [  # codice, descr, cliente, creazione, consegna, stato, disabilitata, manager
        ("S1001", "Chiusa con nota di credito", "00356", "2021-06-08", "2022-12-31", CHIUSA, "0", "S0066"),
        ("S1001V01", "Variante", "00356", "2021-07-01", "1799-12-31", CHIUSA, "0", "S0066"),
        ("S1001RB", "Variante sospesa e disabilitata", "00356", "2021-07-01", "1799-12-31", SOSP, "1", "S0066"),
        ("S1002", "Aperta con residuo", "00356", "2025-01-10", "1799-12-31", INCORSO, "0", "S0011"),
        ("S1003", "Aperta da chiudere", "00356", "2025-02-10", "1799-12-31", INCORSO, "0", "S0011"),
        ("S1004", "Aperta senza movimenti", "00356", "2026-11-17", "1799-12-31", INCORSO, "0", "S0399"),
        ("S1005", "Capo non piu in azienda", "00356", "2024-01-01", "1799-12-31", INCORSO, "0", "S0183"),
        ("S1006", "Interna", "00010", "2024-01-01", "1799-12-31", INCORSO, "0", "S0066"),
        ("S1007", "Sospesa senza movimenti", "00356", "2012-01-01", "1799-12-31", SOSP, "1", "S0066"),
        ("S1011", "Sospesa con movimenti", "00356", "2020-01-01", "1799-12-31", SOSP, "0", "S0066"),
        ("S1011V01", "Variante chiusa", "00356", "2020-02-01", "1799-12-31", CHIUSA, "0", "S0066"),
        ("SM0001", "Economia", "00356", "2024-01-01", "1799-12-31", INCORSO, "0", "S0066"),
        ("S1008", "Chiusa senza storico ne consegna", "00356", "2023-01-01", "1799-12-31", CHIUSA, "0", "S0066"),
        ("S1009", "Aperta con acconto non stornato", "00356", "2026-09-01", "1799-12-31", INCORSO, "0", "S0066"),
        ("S1010", "Chiusa con acconto stornato", "00356", "2025-04-01", "1799-12-31", CHIUSA, "0", "S0066"),
        ("S1012", "Capo con codice non in elenco", "00356", "2026-11-01", "1799-12-31", INCORSO, "0", "S9999"),
    ]
    for j, d, cl, cre, con, st, dis, man in jobs:
        c.execute("INSERT INTO MA_Jobs VALUES (?,?,?,?,?,?,?,?,?,?)", (j, d, cl, cre, con, st, dis, 25034752, "", "QUADRIEL" if len(j) > 5 else "INSTALEL"))
        c.execute("INSERT INTO IM_JobsSummary VALUES (?,?)", (j, man))
    c.executemany("INSERT INTO IM_JobsHistoryStates VALUES (?,?,?,?)", [
        ("S1001", 1, NUOVA, "2021-03-18"), ("S1001", 2, CHIUSA, "2026-10-22"), ("S1001V01", 1, CHIUSA, "2022-01-05")])
    c.executemany("INSERT INTO IM_JobsCostsRevenuesSummary (Job,PeriodYear,PeriodMonth,DocumentType,TotalCosts,TotalRevenues) VALUES (?,?,?,?,?,?)", [
        ("S1001", 2021, 6, RIC, 0, 1000.0), ("S1001", 2022, 2, NC, 0, 100.0),          # ricavi = 1000 - 100
        ("S1001", 2021, 6, 111, 400.0, 0), ("S1001V01", 2021, 8, 111, 50.0, 0),          # costi 450
        ("S1001RB", 2021, 9, 111, 0.0, 0),                                              # variante disabilitata con un movimento a zero
        ("S1001", 2028, 3, 111, 155.2, 0), ("S1001", 1820, 5, 111, 520.8, 0),             # periodi impossibili: esclusi
        ("S1002", 2026, 11, RIC, 0, 500.0), ("S1002", 2026, 11, 111, 200.0, 0),            # mese corrente incluso
        ("S1003", 2026, 5, RIC, 0, 997.0), ("S1003", 2026, 5, 111, 100.0, 0),
        ("S1005", 2026, 5, RIC, 0, 10.0), ("S1008", 2024, 1, RIC, 0, 50.0), ("SM0001", 2026, 1, RIC, 0, 99.0),
        ("S1006", 2026, 1, 111, 5.0, 0),
        ("S1011", 2020, 3, 111, 5209.0, 0),                                             # sospesa ma con costi
        ("S1009", 2026, 9, ACC, 0, 1000.0),                                               # acconto 20% su ordine 5000
        ("S1010", 2025, 4, ACC, 0, 200.0), ("S1010", 2025, 5, RIC, 0, 800.0)])            # finale 1000 con storno -200
    c.execute("UPDATE IM_JobsCostsRevenuesSummary SET TBModified = '2026-11-30 08:55:58'")
    # costi dai DOCUMENTI (vista della Cronostoria): bolla +400 e fattura +50 come nel riepilogo; due fatture con data impossibile
    D = "INSERT INTO Vw_EstrattoContoVariantiFATT (CommessaAcq, DtaDocAcq, EnumTipoDocumento, ActionOnEconomicAnalysis, Annullato, ImponibileAcq) VALUES (?,?,?,?,?,?)"
    c.executemany(D, [
        ("S1001", "2021-06-10", 6684684, 6291457, 0, 400.0), ("S1001V01", "2021-08-20", 6684685, 6291457, 0, 50.0),
        ("S1001", "2028-03-10", 6684685, 6291457, 0, 155.2), ("S1001", "1820-05-02", 6684685, 6291457, 0, 520.8),
        ("S1001", "2021-06-12", 6684685, 6291457, 1, 9999.0),                      # annullata: ignorata
        ("S1001", "2021-06-13", 6684677, 6291457, 0, 7777.0),                      # fattura di vendita: non è un costo
        ("S1001", "2022-02-01", 6684678, 6291457, 0, 100.0),                       # nota di credito
        ("S1002", "2026-11-05", 6684685, 6291457, 0, 200.0), ("S1002", "2026-11-06", 6684681, 6291458, 0, 50.0),   # DDT che sottrae
        ("S1003", "2026-05-10", 6684685, 6291457, 0, 100.0), ("S1003", "2026-05-11", 6684685, 6291457, 0, 700.0),  # 700 € oltre il riepilogo
    ])
    c.execute("INSERT INTO Vw_EstrattoContoVariantiFATT (CommessaAcq, DtaDocAcq, EnumTipoDocumento, ActionOnEconomicAnalysis, Annullato, ImponibileAcq, Consegnato) VALUES ('S1001', '2026-02-01', 6684687, 0, 0, 1234.5, 0)")
    c.execute("UPDATE Vw_EstrattoContoVariantiFATT SET NrDocAcq = 'F/12' WHERE EnumTipoDocumento = 6684677")
    c.execute("UPDATE Vw_EstrattoContoVariantiFATT SET NrDocAcq = 'NC/3' WHERE EnumTipoDocumento = 6684678")
    c.execute("INSERT INTO IM_WorkingReports VALUES (1, '2026-11-20', '2026-11-30 09:05:23'), (2, '1820-01-01', NULL)")
    c.execute("INSERT INTO IM_WorkingReportsDetails VALUES ('S1002', 1, 7200, 7200, 30.0, 0, 0, 0, 0, 0, 0, 0, 0, 1)")   # 2 h x 30 = 60
    c.execute("INSERT INTO IM_WorkingReportsDetails VALUES ('S1002', 2, 3600, 3600, 10.0, 0, 0, 0, 0, 0, 0, 0, 0, 1)")   # rapportino con data impossibile: 10
    c.execute("INSERT INTO MA_SaleDoc VALUES ('2026-11-29 10:00:00', NULL, NULL, NULL, NULL, 0)")
    c.executemany("INSERT INTO MA_SaleDoc VALUES (NULL,?,?,?,?,?)", [
        (10, DOC_ACC, "000448", "2026-09-28", 100), (11, DOC_ACC, "000187", "2025-04-11", 0), (12, 3407874, "000234", "2025-05-07", 101)])
    RATA, INC = CFG["sql"]["partite_rata"], CFG["sql"]["partite_incasso"]
    c.executemany("INSERT INTO MA_PyblsRcvbls VALUES (?,?,?,?)", [(100, 1220.0, "1", "0"), (101, 976.0, "0", "0")])
    c.executemany("INSERT INTO MA_PyblsRcvblsDetails (PymtSchedId, InstallmentType, InstallmentDate, Amount) VALUES (?,?,?,?)", [
        (100, RATA, "2026-10-31", 1220.0), (100, INC, "2026-11-25 00:00:01", 1220.0),   # acconto IVA compresa, incassato con 25 giorni di ritardo
        (101, RATA, "2025-06-30", 976.0), (101, INC, "2025-07-10", 488.0)])             # finale: metà incassata, il resto scaduto
    DARE, AVERE, CLI, FOR = 4980736, 4980737, 3211264, 3211265
    c.executemany("INSERT INTO Vw_MA_PyblsRcvblsDetails (Job, CustSuppType, PymtSchedId, InstallmentType, DebitCreditSign, InstallmentDate, PayableAmountInBaseCurr, Notes) VALUES (?,?,?,?,?,?,?,?)", [
        ("S1009", CLI, 100, RATA, DARE, "2026-10-31", 1220.0, None), ("S1009", CLI, 100, INC, AVERE, "2026-11-25 00:00:01", 1220.0, None),
        ("S1010", CLI, 101, RATA, DARE, "2025-06-30", 976.0, None), ("S1010", CLI, 101, INC, AVERE, "2025-07-10", 488.0, None),
        ("S1010", FOR, 200, RATA, AVERE, "2025-05-15", 500.0, None), ("S1010", FOR, 200, INC, DARE, "2025-06-15", 500.0, None),
        ("S1010", CLI, 100, RATA, AVERE, "2025-05-20", 300.0, "Rapportino")])         # rapportino: stesso numero di una partita vera
    # fattura fornitore da 900 su tre commesse: la vista ripete la rata intera (900) per ognuna; quote 600 / 200 / 100
    c.executemany("INSERT INTO Vw_MA_PyblsRcvblsDetails (Job, CustSuppType, PymtSchedId, InstallmentType, DebitCreditSign, InstallmentDate, PayableAmountInBaseCurr, Notes, SumTotalAmount) VALUES (?,?,?,?,?,?,?,?,?)", [
        (j, FOR, 300, t, sg, d, 900.0, None, q) for j, q in (("S1009", 600.0), ("S1009V01", 200.0), ("S1002", 100.0))
        for t, sg, d in ((RATA, AVERE, "2026-10-10"), (INC, DARE, "2026-11-10"))])
    # RiBa del cliente su S1002: presentata il 10/11, scade il 31/12 (futura) -> non incassata; altra RiBa scaduta il 31/10 -> incassata il 31/10
    RIBA = 2686981
    c.executemany("INSERT INTO MA_SaleDoc VALUES (NULL,?,?,?,?,?)", [(13, 3407874, "000300", "2026-09-30", 102)])
    c.executemany("INSERT INTO MA_SaleDocDetail VALUES (?,?,?,?,?)", [("S1002", 820.0, 0, 13, "Lavori")])
    c.executemany("INSERT INTO MA_PyblsRcvbls VALUES (?,?,?,?)", [(102, 1000.0, "1", "0")])
    c.executemany("INSERT INTO MA_PyblsRcvblsDetails VALUES (?,?,?,?,?,?)", [
        (102, RATA, "2026-10-31", 500.0, 1, RIBA), (102, INC, "2026-09-10", 500.0, 1, RIBA),
        (102, RATA, "2026-12-31", 500.0, 2, RIBA), (102, INC, "2026-11-10", 500.0, 2, RIBA)])
    c.executemany("INSERT INTO Vw_MA_PyblsRcvblsDetails VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
        ("S1002", CLI, 102, RATA, DARE, "2026-10-31", 500.0, None, 820.0, 1, RIBA), ("S1002", CLI, 102, INC, AVERE, "2026-09-10", 500.0, None, 820.0, 1, RIBA),
        ("S1002", CLI, 102, RATA, DARE, "2026-12-31", 500.0, None, 820.0, 2, RIBA), ("S1002", CLI, 102, INC, AVERE, "2026-11-10", 500.0, None, 820.0, 2, RIBA)])
    c.execute("INSERT INTO MA_SaleOrd VALUES (1,'2025-01-20'),(2,'2025-02-20'),(3,'2026-09-07'),(4,'2025-04-01')")
    c.executemany("INSERT INTO MA_SaleOrdDetails VALUES (?,?,?,?,?)", [
        (1, "S1002", 1000.0, "2027-02-28", "0"), (1, "S1002", 300.0, "2027-02-28", "1"),   # riga annullata: ignorata
        (2, "S1003", 1000.0, "2026-06-30", "0"), (3, "S1009", 5000.0, "2027-06-30", "0"), (4, "S1010", 1000.0, "2025-05-30", "0")])
    c.executemany("INSERT INTO MA_SaleDocDetail (Job, TaxableAmount, SaleOrdId) VALUES (?,?,?)", [
        ("S1002", 900.0, 1), ("S1002", 55.0, 0),                                          # senza ordine: ignorata
        ("S1003", 997.0, 2)])
    c.executemany("INSERT INTO MA_SaleDocDetail VALUES (?,?,?,?,?)", [
        ("", 0.0, 0, 10, "Ordine n. PE22506-040"), ("S1009", 1000.0, 0, 10, "Acconto 20%"),   # acconto: riga con la commessa
        ("S1010", 200.0, 0, 11, "Acconto per fornitura quadro"),
        ("S1010", 1000.0, 4, 12, "Fornitura quadro"), ("S1010", -200.0, 0, 12, "Acconto per fornitura quadro")])  # storno
    return c


class SqlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = cls.raw = S.leggi(db(), CFG)
        cls.com, cls.esc = S.costruisci(raw, CFG, {"S1001": {"dato_da_verificare": True, "nota": "x"}}, oggi=date(2026, 11, 30))
        cls.c = {x["codice"]: x for x in cls.com}

    def test_ricavi_note_credito_e_costi_con_periodi(self):
        c = self.c["S1001"]
        self.assertAlmostEqual(c["ricavi"], 900.0)         # 1000 - 100
        self.assertAlmostEqual(c["costi"], 1126.0)         # i periodi fuori range restano nel totale e sono segnalati
        self.assertIn("documenti_data_errata", c["anomalie"])
        self.assertEqual(c["data_errata"]["righe"], 2)
        self.assertEqual(c["fm"], {"2021-06": 1000.0, "2022-02": -100.0})
        self.assertEqual(c["cliente"], "RAI SPA")          # il cliente, non il fornitore con lo stesso codice
        # come la Cronostoria: ricarico = (ricavi - costi) / costi; ordini a fornitore aperti = righe non consegnate
        self.assertAlmostEqual(c["ricarico_pct"], -226.0 / 1126.0 * 100, places=1)
        self.assertAlmostEqual(c["ordini_fornitore_aperti"], 1234.5)
        self.assertAlmostEqual(c["costi_previsti"], 1126.0 + 1234.5)

    def test_chiusura_da_storico_e_stato(self):
        c = self.c["S1001"]
        self.assertEqual((c["stato"], c["chiusura"], c["chiusura_origine"]), ("Chiusa", "2026-10-22", "storico stati"))
        self.assertEqual(c["apertura"], "2021-06-08")
        self.assertIn("chiusa_senza_data", self.c["S1008"]["anomalie"])

    def test_fatture_di_acconto(self):
        a = self.c["S1009"]                                # aperta: acconto fatturato, non ancora stornato
        self.assertAlmostEqual(a["ricavi"], 1000.0)
        self.assertEqual((a["ordine"], a["residuo"], a["acconti_da_stornare"]), (5000.0, 4000.0, 1000.0))
        self.assertIn(["2026-09-28", "000448", "Fattura di acconto", 1000.0], a["fatture_emesse"])
        b = self.c["S1010"]                                # chiusa: acconto + finale al netto dello storno = ordine, niente doppio conteggio
        self.assertAlmostEqual(b["ricavi"], 1000.0)
        self.assertEqual(b["acconti_da_stornare"], 0.0)
        self.assertNotIn("acconto_non_stornato", b["anomalie"])

    def test_capo_con_codice_sconosciuto_non_sparisce_in_silenzio(self):
        self.assertNotIn("S1012", self.c)                                  # resta esclusa come prima…
        self.assertEqual(self.esc["capo_sconosciuto"], ["S1012|S9999"])    # …ma viene segnalata con il suo codice
        self.assertNotIn("S1012", self.esc["capi_non_attivi"])

    def test_tipologia(self):
        c = self.c["S1001"]                                # principale INSTALEL, variante S1001V01 QUADRIEL
        self.assertEqual((c["tipologia"], c["tipologia_descr"], c["tipologie_varianti"]), ("INSTALEL", "Installazioni elettriche", ["QUADRIEL"]))

    def test_verifica_segue_mago_per_le_aperte(self):
        att = {"S1001": {"ricavi": 800.0}, "S1002": {"ricavi": 400.0}}       # S1001 chiusa (900 in Mago), S1002 aperta (500)
        v = {x["commessa"]: x for x in S.verifica(self.com, att)}
        self.assertEqual((v["S1001"]["ok"], v["S1001"]["aggiornato"]), (False, False))   # chiusa: differenza vera
        self.assertEqual((v["S1002"]["ok"], v["S1002"]["aggiornato"]), (True, True))     # aperta: segue Mago
        import tempfile, os
        f = os.path.join(tempfile.mkdtemp(), "rif.json")
        self.assertEqual(S.aggiorna_riferimenti(f, att, list(v.values()), "2026-12-01T10:00:00"), 1)
        self.assertEqual(json.load(open(f))["S1002"]["ricavi"], 500.0)

    def test_nomi_tipologie(self):
        raw = dict(tipologie_nomi=[("INSTALEL", "INSTALLAZIONI ELETTRICHE"), ("BIOMASSA", ""), ("NUOVA", "nuova tipologia")])
        n = S.nomi_tipologie(raw, CFG["sql"])
        self.assertEqual((n["INSTALEL"], n["NUOVA"]), ("Installazioni elettriche", "Nuova tipologia"))
        self.assertEqual(n["BIOMASSA"], CFG["sql"]["tipologie_commessa"]["BIOMASSA"])   # vuota in Mago: resta quella di configurazione
        self.assertEqual(self.raw["tipologie_nomi"], [])                                   # tabella non leggibile: nessun errore

    def test_fatturato_tipologie(self):
        ft = S.fatturato_tipologie(self.raw, CFG, self.com, oggi=date(2026, 11, 30))
        self.assertEqual(ft["mesi"]["2021-06"]["INSTALEL"][0], 1000.0)        # S1001 nel perimetro
        self.assertEqual(ft["mesi"]["2022-02"]["INSTALEL"][0], -100.0)        # nota di credito
        self.assertEqual(ft["mesi"]["2026-01"]["QUADRIEL"][1], 99.0)          # SM0001 in economia, con la sua tipologia
        self.assertEqual(ft["mesi"]["2026-05"]["INSTALEL"][2], 10.0)          # S1005: capo non più in azienda -> «altre»
        self.assertEqual(ft["mesi"]["2026-09"]["INSTALEL"][0], 1000.0)        # S1009: fattura di acconto

    def test_riba_alla_scadenza(self):
        cf = self.c["S1002"]["cash_flow"]
        self.assertEqual(cf["mesi"]["2026-10"][0], 500.0)                  # RiBa scaduta: incassata alla scadenza (non a settembre)
        self.assertNotIn("2026-09", cf["mesi"])
        self.assertEqual(cf["mesi"]["2026-12"][3], 500.0)                  # RiBa presentata ma futura: incasso previsto a dicembre
        f = self.c["S1002"]["fatture_incassi"][0]
        self.assertEqual((f["saldata"], f["data_incasso"]), (False, "2026-10-31"))
        self.assertAlmostEqual(f["residuo"], 410.0)                        # metà dell'imponibile ancora da incassare

    def test_variante_disabilitata_non_tiene_aperta(self):
        c = self.c["S1001"]                                                # S1001RB sospesa e disabilitata (come S1120RB)
        self.assertEqual((c["stato"], c["chiusura"]), ("Chiusa", "2026-10-22"))

    def test_sospesa_con_movimenti_esclusa(self):
        self.assertNotIn("S1011", self.c)                                  # lavoro mai fatto: non compare anche se ha costi
        self.assertIn("S1011", self.esc["sospese"])

    def test_cash_flow(self):
        cf = self.c["S1010"]["cash_flow"]
        self.assertEqual((cf["incassi"], cf["pagamenti_fornitori"], cf["personale"]), (488.0, 500.0, 300.0))
        self.assertEqual((cf["incassi_previsti"], cf["scaduto_clienti"], cf["saldo"], cf["saldo_previsto"]), (488.0, 488.0, -312.0, 176.0))
        self.assertEqual(cf["mesi"]["2025-05"], [0.0, 0.0, 300.0, 0.0, 0.0])
        self.assertEqual(cf["mesi"]["2026-11"][3], 488.0)                  # residuo scaduto: nel mese corrente
        self.assertEqual(self.c["S1009"]["cash_flow"]["mesi"]["2026-11"][0], 1220.0)
        self.assertEqual(self.c["S1009"]["cash_flow"]["pagamenti_fornitori"], 800.0)   # 600 + 200 delle due righe della stessa commessa, non 1800
        self.assertEqual(self.c["S1002"]["cash_flow"]["pagamenti_fornitori"], 100.0)   # quota, non 900

    def test_incassi(self):
        a = self.c["S1009"]["fatture_incassi"][0]          # acconto 1000 + IVA, saldato il 25/11 (scadenza 31/10)
        self.assertEqual((a["nr"], a["tipo"], a["saldata"], a["incassato"], a["residuo"], a["giorni_ritardo"]),
                         ("000448", "Fattura di acconto", True, 1000.0, 0.0, 25))
        self.assertEqual((self.c["S1009"]["incassato"], self.c["S1009"]["scaduto"]), (1000.0, 0.0))
        b = self.c["S1010"]                                # finale imponibile 800 (1000 - storno 200), metà incassata, resto scaduto
        f = b["fatture_incassi"][0]
        self.assertEqual((f["imponibile"], f["incassato"], f["residuo"], f["scaduto"], f["scadenza"]), (800.0, 400.0, 400.0, 400.0, "2025-06-30"))
        self.assertEqual((b["da_incassare"], b["scaduto"], b["fatture_scadute"]), (400.0, 400.0, 1))
        self.assertEqual(f["giorni_ritardo"], (date(2026, 11, 30) - date(2025, 6, 30)).days)

    def test_residuo_e_da_chiudere(self):
        c = self.c["S1002"]
        self.assertEqual((c["ordine"], c["residuo"]), (1000.0, 500.0))     # residuo = ordine - ricavi netti (regola A dell'11/12/2026), riga d'ordine annullata esclusa
        self.assertEqual(c["ultima_attivita"], "2027-02-28")
        d = self.c["S1003"]
        self.assertTrue(d["da_chiudere"] and d["ordine"] is None and d["residuo"] is None)

    def test_senza_movimenti_e_esclusioni(self):
        c = self.c["S1004"]
        self.assertTrue(c["in_avvio"] and "aperta_senza_ordini" in c["anomalie"] and c["capo"] == "DESSÌ ALESSANDRO")
        self.assertNotIn("S1005", self.c); self.assertEqual(self.esc["capi_non_attivi"], ["S1005"])
        self.assertEqual(self.esc["interne"], ["S1006"]); self.assertEqual(self.esc["sospese"], ["S1007", "S1011"])
        self.assertFalse([k for k in self.c if k.startswith("SM")])
        self.assertTrue(self.c["S1001"]["dato_da_verificare"])

    def test_costi_dai_documenti(self):
        c1 = self.c["S1001"]
        self.assertAlmostEqual(c1["costi"], 1126.0)             # 400+50+155,2+520,8; annullata e fattura di vendita escluse
        c2 = self.c["S1002"]
        self.assertAlmostEqual(c2["costi"], 200 - 50 + 60 + 10)  # fattura + DDT che sottrae + ore (anche col rapportino datato 1820)
        self.assertEqual(c2["data_errata"]["righe"], 1)
        c3 = self.c["S1003"]
        self.assertAlmostEqual(c3["costi"], 800.0)

    def test_costi_di_una_commessa_per_tipo(self):
        conn = db()
        righe = {(t, a): float(v) for t, a, v in S.costi_commessa_documenti(conn, "S1002")}
        self.assertEqual(righe, {(6684685, 6291457): 200.0, (6684681, 6291458): 50.0})
        self.assertAlmostEqual(sum(float(v or 0) for (v,) in S.costi_commessa_rapportini(conn, "S1002")), 70.0)

    def test_dettaglio_commessa(self):
        c = self.c["S1002"]
        self.assertEqual(c["costi_tipo"], {"Fatture di acquisto": 200.0, "Ore dei rapportini": 70.0, "DDT (prelievi da magazzino)": -50.0})
        self.assertAlmostEqual(c["ore_lavorate"], 3.0)                       # 2 h + 1 h
        self.assertAlmostEqual(sum(c["fm_costi"].values()), c["costi"])      # la serie mensile somma ai costi
        c1 = self.c["S1001"]
        self.assertEqual(c1["fatture_emesse"], [["2021-06-13", "F/12", "Fattura", 7777.0], ["2022-02-01", "NC/3", "Nota di credito", -100.0]])
        self.assertAlmostEqual(c1["fatture_emesse_totale"], 7677.0)

    def test_chiusura_senza_data_resta_senza_data(self):
        c = self.c["S1008"]
        self.assertIsNone(c["chiusura"]); self.assertIn("chiusa_senza_data", c["anomalie"])    # niente stima dalla consegna

    def test_freschezza(self):
        f = S.freschezza(self.raw, CFG, datetime(2026, 11, 30, 12, 0))
        self.assertEqual((f["stato"], f["ricalcolo_il"]), ("ok", "2026-11-30T08:55:58"))
        self.assertEqual(f["documenti_dopo_ricalcolo"], ["rapportini"])            # la fattura di ieri è precedente
        self.assertIsNone(f["ultime_modifiche"]["doc_acquisto"])                   # tabella assente: ignorata, non blocca
        self.assertTrue(f["lettura_coerente"])
        self.assertEqual(S.freschezza(self.raw, CFG, datetime(2026, 12, 3, 9, 0))["stato"], "scaduto")

    def test_solo_select(self):
        old = S.Q["commesse"]
        S.Q["commesse"] = "DELETE FROM MA_Jobs"
        try:
            with self.assertRaises(RuntimeError):
                S._select(db(), "commesse")
        finally:
            S.Q["commesse"] = old


if __name__ == "__main__":
    unittest.main()
