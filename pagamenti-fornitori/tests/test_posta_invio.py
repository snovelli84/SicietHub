import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pagamenti import decisioni, posta_invio


class Prove(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        decisioni.DB = Path(self.d.name) / "d.db"
        self.dec_orig = decisioni.A.get("invio_mail")
        decisioni.A["invio_mail"] = True
        self.inviati = []

    def tearDown(self):
        decisioni.A["invio_mail"] = self.dec_orig
        self.d.cleanup()

    def invia(self, servizio, dest, ogg, corpo, conf):
        self.inviati.append((servizio, dest, ogg))
        return True, "inviata"

    def mail(self, dest):
        with decisioni._conn() as c:
            decisioni._registra_mail(c, dest, "Ogg", "Corpo", "nuova", 1)

    def test_spento_non_parte(self):
        self.mail("a@siciet.it")
        self.assertEqual(posta_invio.spedisci({"invio_attivo": False}, invia=self.invia), 0)
        self.assertEqual(self.inviati, [])

    def test_prova_non_parte_mai_neppure_dopo(self):
        decisioni.A["invio_mail"] = False
        self.mail("a@siciet.it")
        decisioni.A["invio_mail"] = True
        self.assertEqual(posta_invio.spedisci({"invio_attivo": True}, invia=self.invia), 0)

    def test_indirizzo_da_ad_e_non_trovato(self):
        self.mail("MOTTOLA ALDO (indirizzo da AD)")
        self.mail("IGNOTO TIZIO (indirizzo da AD)")
        r = lambda n: "aldo.mottola@siciet.it" if "MOTTOLA" in n else None
        self.assertEqual(posta_invio.spedisci({"invio_attivo": True}, risolvi=r, invia=self.invia), 1)
        self.assertEqual(self.inviati[0][:2], ("pagamenti", ["aldo.mottola@siciet.it"]))
        esiti = [x["esito_invio"] for x in decisioni.registro_mail()]
        self.assertIn("indirizzo non trovato", esiti)
        self.assertIn("inviata", esiti)
        self.assertEqual(posta_invio.spedisci({"invio_attivo": True}, risolvi=r, invia=self.invia), 0)   # niente doppioni


if __name__ == "__main__":
    unittest.main()
