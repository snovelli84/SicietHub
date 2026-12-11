import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from telefonia import archivio as A, lettura as L

ARRIVI = Path(__file__).resolve().parent.parent / "data" / "arrivi"


class TestNumeri(unittest.TestCase):
    def test_formati(self):
        self.assertEqual(L._eur("1.286,00"), 1286.0)
        self.assertEqual(L._eur("11.99"), 11.99)
        self.assertEqual(L._durata("01:40:03"), 6003)
        self.assertEqual(L._num_it("1.891"), 1891)
        self.assertEqual(L._solo_cifre("+39 348 709 4320"), "3487094320")


class TestArchivio(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.c = A.apri(Path(self.t.name) / "t.db")

    def tearDown(self):
        self.c.close(); self.t.cleanup()

    def test_assegna_e_toglie(self):
        A.assegna(self.c, "348 709 4320", "Mario Rossi", "Simone")
        self.assertEqual(self.c.execute("select assegnatario,fonte from assegnatari").fetchone()[:], ("Mario Rossi", "manuale"))
        A.assegna(self.c, "3487094320", "")
        self.assertIsNone(self.c.execute("select 1 from assegnatari").fetchone())

    def test_assegnazione_manuale_non_si_sovrascrive(self):
        A.assegna(self.c, "3487094320", "Mario Rossi")
        A.importa_nomi(self.c, [("3487094320", "Altro Nome")], "portale")
        self.assertEqual(self.c.execute("select assegnatario from assegnatari").fetchone()[0], "Mario Rossi")

    @unittest.skipUnless(ARRIVI.exists() and any(ARRIVI.glob("*.pdf")), "PDF di prova non presenti")
    def test_importa_senza_duplicati_e_totali(self):
        A.importa_cartella(self.c, ARRIVI)
        r = A.importa_cartella(self.c, ARRIVI)
        self.assertEqual(r["nuovi"], 0)
        for d in A.riepilogo_costi(self.c):
            if d["operatore"] == "iliad":                       # Iliad: la somma delle linee è l'imponibile del riepilogo
                self.assertGreater(d["somma_linee"], 0)
            else:
                self.assertEqual(d["linee"], 80)                # 45 SIM, 2 dati, 33 interni (una SIM può occupare due pagine)


if __name__ == "__main__":
    unittest.main()
