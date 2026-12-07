import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import posta

CONF = {"invio_attivo": False, "relay": {"host": "x", "porta": 25, "starttls": False},
        "mittenti": {"pagamenti": {"da": "pagamenti.fornitori@siciet.it", "nome": "SICIET Pagamenti Fornitori", "prefisso": "[Pagamenti]"}},
        "domini_ammessi": ["siciet.it"]}


class Finto:
    inviati = []
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def send_message(self, m): Finto.inviati.append(m)


class Prove(unittest.TestCase):
    def test_spento_non_invia(self):
        Finto.inviati.clear()
        self.assertEqual(posta.invia("pagamenti", ["a@siciet.it"], "x", "y", CONF, trasporto=Finto), (False, "modalità prova: invio spento"))
        self.assertEqual(Finto.inviati, [])

    def test_mittente_e_prefisso(self):
        Finto.inviati.clear()
        c = dict(CONF, invio_attivo=True)
        self.assertEqual(posta.invia("pagamenti", ["a@siciet.it"], "Fattura", "corpo", c, trasporto=Finto), (True, "inviata"))
        m = Finto.inviati[0]
        self.assertIn("pagamenti.fornitori@siciet.it", m["From"])
        self.assertEqual(m["Subject"], "[Pagamenti] Fattura")

    def test_destinatari_esterni_o_iniettati_rifiutati(self):
        c = dict(CONF, invio_attivo=True)
        for d in ("x@esterno.com", "a@siciet.it\nBcc: x@esterno.com", "a@siciet.it, b@esterno.com", "senza-chiocciola"):
            ok, esito = posta.invia("pagamenti", [d], "x", "y", c, trasporto=Finto)
            self.assertFalse(ok, d)
            self.assertTrue(esito.startswith("rifiutata"), d)

    def test_oggetto_senza_a_capo(self):
        m = posta.costruisci("pagamenti", ["a@siciet.it"], "riga1\r\nBcc: x@e.com", "c", CONF)
        self.assertNotIn("\n", m["Subject"])

    def test_destinatario_di_prova(self):
        c = dict(CONF, destinatario_prova="me@siciet.it")
        m = posta.costruisci("pagamenti", ["capo@siciet.it"], "Sollecito", "c", c)
        self.assertEqual(m["To"], "me@siciet.it")
        self.assertIn("capo@siciet.it", m["Subject"])
        self.assertNotIn("capo@siciet.it", m["To"])
        with self.assertRaises(ValueError):
            posta.costruisci("pagamenti", ["capo@siciet.it"], "x", "c", dict(c, destinatario_prova="x@esterno.com"))

    def test_servizio_sconosciuto_e_relay_vuoto(self):
        self.assertTrue(posta.invia("altro", ["a@siciet.it"], "x", "y", CONF)[1].startswith("rifiutata"))
        c = dict(CONF, invio_attivo=True, relay={})
        self.assertEqual(posta.invia("pagamenti", ["a@siciet.it"], "x", "y", c)[1], "relay non configurato")

    def test_rete_in_errore_non_solleva(self):
        class Rotto(Finto):
            def __enter__(self): raise OSError("rete giù")
        c = dict(CONF, invio_attivo=True)
        ok, esito = posta.invia("pagamenti", ["a@siciet.it"], "x", "y", c, trasporto=Rotto)
        self.assertFalse(ok); self.assertIn("errore di invio", esito)


if __name__ == "__main__":
    unittest.main()
