import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import richieste  # noqa: E402


class Richieste(unittest.TestCase):
    def setUp(self):
        self.db = str(Path(tempfile.mkdtemp()) / "t.db")

    def test_fatturare_solo_importo_e_commessa(self):
        self.assertIsNotNone(richieste.crea("fatturare", {"commessa": "S1", "importo": "1.250,50"}, "A", "A", self.db)[0])
        self.assertEqual(richieste.crea("fatturare", {"commessa": "S1", "importo": "0"}, "A", "A", self.db)[0], None)
        self.assertEqual(richieste.crea("fatturare", {"importo": "5"}, "A", "A", self.db)[0], None)
        self.assertEqual(richieste.elenco("fatturare", db=self.db)[0]["dati"]["importo"], 1250.5)

    def test_stati_e_motivo_rifiuto(self):
        rid, _ = richieste.crea("apertura", {"cliente": "X", "lavoro": "Y", "importo": "10"}, "A", "A", self.db)
        self.assertIn("codice", richieste.cambia_stato(rid, "evasa", "", "", "Amm", self.db)[1])
        self.assertIn("motivo", richieste.cambia_stato(rid, "rifiutata", "", "", "Amm", self.db)[1])
        r, err = richieste.cambia_stato(rid, "evasa", "S2060", "", "Amm", self.db)
        self.assertEqual((r["stato"], r["esito"], err), ("evasa", "S2060", None))
        self.assertIn("aperta", richieste.mail_esito(r)[2])

    def test_si_chiude_quando_la_commessa_e_creata(self):
        rid, _ = richieste.crea("apertura", {"cliente": "X", "lavoro": "Y", "importo": "10"}, "A", "A", self.db)
        self.assertIn("S2060", richieste.cambia_stato(rid, "in_lavorazione", "x", "", "Amm", self.db)[1] or "S2060")
        r, err = richieste.cambia_stato(rid, "in_lavorazione", "s2060", "", "Amm", self.db)
        self.assertEqual((r["stato"], r["esito"]), ("in_lavorazione", "S2060"))
        self.assertEqual(richieste.chiudi_per_codice("S9999", self.db), [])
        self.assertEqual(richieste.chiudi_per_codice("S2060", self.db), [rid])
        self.assertEqual(richieste.leggi(rid, self.db)["stato"], "evasa")

    def test_fatturare_si_chiude_con_la_fattura_di_mago(self):
        r1, _ = richieste.crea("fatturare", {"commessa": "S1", "importo": "1000"}, "A", "A", self.db)
        r2, _ = richieste.crea("fatturare", {"commessa": "S1", "importo": "500"}, "A", "A", self.db)
        r3, _ = richieste.crea("fatturare", {"commessa": "S2", "importo": "70"}, "A", "A", self.db)
        mago = {"S1": [("000527", "2026-12-10", 1000.0)], "S2": []}
        fatte = richieste.controlla_fatture(lambda c, da: mago[c], self.db)
        self.assertEqual([x[0] for x in fatte], [r1])                 # una fattura chiude una sola richiesta
        self.assertEqual(richieste.leggi(r1, self.db)["esito"], "fattura 000527 del 10/12/2026")
        self.assertEqual(richieste.leggi(r2, self.db)["stato"], "inviata")
        self.assertEqual(richieste.leggi(r3, self.db)["stato"], "inviata")

    def test_capo_vede_solo_le_sue(self):
        richieste.crea("fatturare", {"commessa": "S1", "importo": "5"}, "Roberto", "BENNI ROBERTO", self.db)
        richieste.crea("fatturare", {"commessa": "S2", "importo": "5"}, "Altro", "ALTRO", self.db)
        st = lambda a, b: a.split()[0].lower() in b.lower()
        self.assertEqual(len(richieste.elenco("fatturare", "Roberto", st, self.db)), 1)
        self.assertEqual(len(richieste.elenco("fatturare", db=self.db)), 2)


if __name__ == "__main__":
    unittest.main()
