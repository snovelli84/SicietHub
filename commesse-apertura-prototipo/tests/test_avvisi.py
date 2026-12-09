import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import avvisi  # noqa: E402

DATI = dict(cliente="LA CAPITANA", breve="MANUFATTO", lavoro="Fornitura manufatto", capo="GIACOMO PICCIOLINI")


class Avvisi(unittest.TestCase):
    def test_cartella_come_la_vedono_le_persone(self):
        self.assertEqual(avvisi.cartella_utente(r"Creata: D:\Siciet\SICIET Commesse\2058 X\10_Com_Var\Q01"),
                         r"K:\SICIET Commesse\2058 X\10_Com_Var\Q01")

    def test_due_mail_capo_e_commesse_con_verbale(self):
        m = avvisi.componi("S2058", DATI, r"Creata: D:\Siciet\SICIET Commesse\2058 X", verbale=b"%PDF")
        self.assertEqual(m[0][0], ["GIACOMO PICCIOLINI"])
        self.assertTrue(m[0][1].startswith("Nuova commessa"))
        self.assertIn("@siciet.it", m[1][0][0])
        self.assertEqual(m[1][4][0][1], b"%PDF")

    def test_variante_usa_il_capo_della_madre(self):
        m = avvisi.componi("S2058Q01", dict(DATI, capo=""), "Creata: x", madre=DATI)
        self.assertEqual(m[0][0], ["GIACOMO PICCIOLINI"])
        self.assertIn("sottocommessa", m[1][1])

    def test_invio_e_indirizzo_non_trovato(self):
        inviate = []
        r = avvisi.invia_tutte("S2058", DATI, "Creata: x", lambda n: None,
                               invia=lambda *a, **k: (inviate.append(a[1]) or (True, "inviata")))
        self.assertEqual(len(inviate), 1)
        self.assertIn("@siciet.it", inviate[0][0])
        self.assertIn("indirizzo non trovato", r)

    def test_con_invio_spento_non_spedisce(self):
        import posta
        conf = dict(posta.carica(), invio_attivo=False, destinatario_prova="")
        r = avvisi.invia_tutte("S2058", DATI, "Creata: x", lambda n: "g.p@siciet.it", conf=conf)
        self.assertIn("invio spento", r)


if __name__ == "__main__":
    unittest.main()
