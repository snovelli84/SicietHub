"""Test della costruzione dell'elenco fatture (dati inventati, nessun accesso a Mago) e del server."""
import sys, unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pagamenti import mago as P  # noqa: E402
import server  # noqa: E402

FOR, RATA, CHI, DARE, AVERE = 3211265, 5505024, 5505025, 4980736, 4980737


def raw():
    return dict(
        partite=[  # pid, fornitore, doc fornitore, data, totale, bloccata, nc, tipo, segno, data rata, forzata, importo, pagamento, rata bloccata
            (1, "F1", "A-10", "2026-11-10", 1220.0, "0", "0", RATA, AVERE, "2027-01-31", None, 1220.0, 2686982, "0"),
            (2, "F1", "A-11", "2026-09-30", 900.0, "0", "0", RATA, AVERE, "2026-01-10", None, 900.0, 2686981, "1"),   # scadenza sospetta, bloccata
            (3, "F2", "B-1", "2026-10-01", 600.0, "0", "0", RATA, AVERE, "2026-11-15", None, 600.0, 2686982, "0"),
            (3, "F2", "B-1", "2026-10-01", 600.0, "0", "0", CHI, DARE, "2026-11-20", None, 600.0, 0, "0"),           # pagata: esclusa
        ],
        documenti=[(1, 101, 9830401, "000100", "2026-11-12", "F1", "S1001", 1000.0, 1220.0),
                   (2, 102, 9830401, "000101", "2026-10-02", "F1", "", 737.7, 900.0)],
        righe_commesse=[(101, "S1001V01", 800.0), (101, "", 50.0), (101, "S2000", 150.0), (102, "", 737.7)],
        ordini=[(101, 55, "26/00055")],
        fornitori=[("F1", "Fornitore Uno"), ("F2", "Fornitore Due")],
        commesse=[("S1001", "Commessa uno"), ("S2000", "Commessa due")],
        allegati=[(9, "PurchaseDocId:101;", "fattura.pdf", ".PDF", 1000), (10, "PurchaseOrdId:55;", "ordine.pdf", ".pdf", 500)])


class Elenco(unittest.TestCase):
    def setUp(self):
        self.F = {f["id"]: f for f in P.costruisci(raw(), {"S1001": "BENNI ROBERTO"}, date(2026, 12, 1))["fatture"]}

    def test_fatture_e_commesse(self):
        self.assertNotIn(3, self.F)                                    # già pagata
        f = self.F[1]
        self.assertEqual((f["numero_fornitore"], f["da_pagare"], f["scadenza"], f["scaduta"]), ("A-10", 1220.0, "2027-01-31", False))
        q = {c["commessa"]: c for c in f["commesse"]}
        self.assertEqual(q["S1001"]["imponibile"], 850.0)             # righe senza commessa alla commessa della testata
        self.assertEqual((q["S1001"]["responsabile"], q["S2000"]["responsabile"]), ("BENNI ROBERTO", "Amministrazione"))
        self.assertEqual([a["estensione"] for a in f["allegati"]], [".pdf"])
        self.assertEqual(f["ordini"][0]["allegati"][0]["id"], 10)

    def test_scadenza_sospetta_e_blocco(self):
        f = self.F[2]
        self.assertTrue(f["scadenza_sospetta"] and f["bloccata_mago"])
        self.assertEqual(f["responsabili"], ["Amministrazione"])       # nessuna commessa: amministrazione

    def test_soglia(self):
        for errata in ({"soglia_euro": "x"}, {"soglia_euro": -1}, {"altro": 1}):
            with self.assertRaises(ValueError):
                server.salva(errata, "test")


if __name__ == "__main__":
    unittest.main()
