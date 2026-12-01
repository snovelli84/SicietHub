"""Test del calcolo del cash flow e della validazione delle impostazioni (dati inventati, nessun accesso a Mago)."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R))
from cashflow import calcola as K  # noqa: E402
from cashflow import estrai as E  # noqa: E402
import server  # noqa: E402

PRED = json.loads((R / "config/predefinite.json").read_text(encoding="utf-8"))
OGGI = date(2026, 12, 1)
M = PRED["mago"]
CLI, FOR, RATA, CHI, DARE, AVERE = M["tipo_cliente"], M["tipo_fornitore"], M["tipo_rata"], M["tipo_chiusura"], M["segno_dare"], 4980737


def raw():
    return dict(
        partite=[  # pid, nr, tipo, segno, data, data_forzata, importo, pagamento, solv, AN_Bank, banca presentazione, cs_tipo, cs, doc, data doc, nc
            (1, 1, RATA, DARE, "2026-12-31", None, 1000.0, 2686982, 1076559872, "", "", CLI, "C1", "F1", "2026-11-30", "0"),
            (2, 1, RATA, DARE, "2026-10-31", None, 600.0, 2686982, 1076559872, "", "", CLI, "C1", "F2", "2026-09-30", "0"),     # scaduta
            (2, 1, CHI, AVERE, "2026-11-05", None, 200.0, 0, 0, "", "", CLI, "C1", "F2", "2026-09-30", "0"),                   # pagata in parte
            (3, 1, RATA, DARE, "2025-01-31", "2050-12-31", 300.0, 2686982, 1076559873, "", "", CLI, "C2", "F3", "2024-12-31", "0"),  # parcheggiata, solvibilità bassa
            (4, 1, RATA, AVERE, "2027-01-15", None, 400.0, 2686981, 1076559872, "", "", FOR, "F9", "A1", "2026-11-20", "0"),
            (4, 2, RATA, AVERE, "2027-02-15", None, 400.0, 2686981, 1076559872, "", "", FOR, "F9", "A1", "2026-11-20", "0"),
            (4, 1, CHI, DARE, "2026-11-25", None, 400.0, 0, 0, "", "", FOR, "F9", "A1", "2026-11-20", "0"),                     # prima rata pagata
        ],
        riba_presentate=[(5, 1, "2026-12-31", 250.0, 1076559872, "", "010", "C1", "F5", "2026-10-31")],   # presentata, scade a fine mese
        doc_vendita=[(1, "S1001", "010")], doc_acquisto=[(4, "S1001", "")],
        anagrafiche=[(CLI, "C1", "Cliente Uno", "050"), (CLI, "C2", "Cliente Due", ""), (FOR, "F9", "Fornitore Nove", "020")],
        banche=[("010", "Banca A", "02021000", "0"), ("020", "Banca B", "01042010", "0")],
        manuali=[  # FEId, descrizione, tipo, riga, data, importo, banca, solv, note, cs_tipo, cs, job, doc
            (10, "STIPENDI", 1261568001, 1, "2026-12-21", 150.0, "010", 0, "Stipendi novembre", 0, "", "", ""),
            (10, "STIPENDI", 1261568001, 2, "2026-11-21", 150.0, "010", 0, "Stipendi ottobre", 0, "", "", ""),        # scaduto non saldato
            (11, "SALDO BANCA", 1261568000, 1, "2026-10-29", 9999.0, "010", 0, "", 0, "", "", ""),
        ],
        piano_conti=[("02021000", "BANCA A C/C", "0"), ("02022000", "BANCA B C/C", "0")],
        saldi_conti=[("02021000", 5000.0, "2026-11-30", 10), ("02022000", 700.0, "2026-11-10", 3)],
    )


class Calcolo(unittest.TestCase):
    def setUp(self):
        self.estr = E.costruisci(raw(), PRED, OGGI)
        self.imp = K.impostazioni_effettive(PRED, {"banche": {"020": {"conti": ["02022000"]}}}, self.estr)

    def test_residui_e_date(self):
        m = {x["id"]: x for x in self.estr["movimenti"]}
        self.assertEqual(m["P1-1"]["importo"], 1000.0)
        self.assertEqual(m["P1-1"]["banca"], "010")                     # banca del documento
        self.assertEqual(m["P2-1"]["importo"], 400.0)                    # 600 - 200 pagati
        self.assertEqual(m["P2-1"]["banca"], "050")                      # banca dell'anagrafica
        self.assertEqual((m["P3-1"]["data"], m["P3-1"]["forzata"]), ("2050-12-31", True))
        self.assertNotIn("P4-1", m)                                      # rata coperta dal pagamento
        self.assertEqual(m["P4-2"]["importo"], -400.0)                   # fornitore: uscita
        self.assertTrue(m["M11-1"]["saldo_banca"])
        self.assertEqual((m["R5-1"]["importo"], m["R5-1"]["data"], m["R5-1"]["banca"]), (250.0, "2026-12-31", "010"))   # RiBa presentata: entrata alla scadenza

    def test_saldo_e_mesi(self):
        r = K.calcola(self.estr, PRED, self.imp, OGGI)
        self.assertEqual(r["saldo_iniziale"], 5700.0)                    # 5000 (02021000) + 700 (02022000 scelto in impostazioni)
        dic = r["righe"][0]
        self.assertEqual(dic["mese"], "2026-12")
        self.assertEqual(dic["entrate"]["Clienti"], 1250.0)              # 1000 + RiBa presentata in scadenza a dicembre
        self.assertEqual(r["scaduto"]["entrate"]["Clienti"], 400.0)     # scaduto nella sua colonna, prima dei mesi
        self.assertEqual(r["scaduto"]["progressivo"], 6100.0)           # saldo di partenza + scaduto
        self.assertEqual(dic["uscite"]["Stipendi"], -150.0)             # quello scaduto non saldato è escluso
        self.assertEqual(r["righe"][2]["uscite"]["Fornitori"], -400.0)
        self.assertEqual(r["totali"]["parcheggiati"]["importo"], 300.0)
        self.assertEqual(r["totali"]["scaduto_manuali"]["numero"], 1)
        self.assertEqual(r["totali"]["saldi_banca_mago_ignorati"]["importo"], 9999.0)
        self.assertEqual(r["kpi"]["saldo_finale"], 5700 + 1400 + 250 - 150 - 400)

    def test_saldo_confermato_e_filtri(self):
        self.imp["banche"]["010"].update(modo="confermato", importo=4800.0, data="2026-11-29")
        r = K.calcola(self.estr, PRED, self.imp, OGGI, dict(scaduto="escluso", scaduto_manuali="mese_corrente", solvibilita_bassa=False, banca="010"))
        b = next(x for x in r["banche"] if x["banca"] == "010")
        self.assertEqual((b["fonte"], b["saldo"], b["differenza_da_proposta"]), ("confermato", 4800.0, 200.0))
        self.assertEqual(r["saldo_iniziale"], 4800.0)                    # solo la banca 010
        self.assertEqual(r["righe"][0]["entrate"]["Clienti"], 1250.0)   # scaduto escluso (la RiBa presentata è sulla banca 010)
        self.assertEqual(r["righe"][0]["uscite"]["Stipendi"], -150.0)
        self.assertEqual(r["scaduto"]["uscite"]["Stipendi"], -150.0)    # manuale scaduto incluso nella colonna Scaduto

    def test_validazione(self):
        att = self.imp
        ok = server.valida({"orizzonte_mesi": 12, "banche": {"010": {"conti": ["02021000"], "modo": "confermato", "importo": 10.5, "data": "2026-11-30", "fido": 0}}}, att)
        self.assertEqual(ok["banche"]["010"]["importo"], 10.5)
        for errato in ({"orizzonte_mesi": 0}, {"banche": {"999": {}}}, {"banche": {"010": {"modo": "confermato"}}},
                       {"banche": {"010": {"conti": ["'; DROP"]}}}, {"voci_informative": [{"importo": "x"}]}):
            with self.assertRaises(server.Errore):
                server.valida(errato, att)


if __name__ == "__main__":
    unittest.main()
