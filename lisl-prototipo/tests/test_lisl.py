import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lisl

BASE = "V00_050613_HVAC_ACCU_SOK976701450_"


class Prove(unittest.TestCase):
    def test_overflow_come_nel_caso_vero(self):
        self.assertLessEqual(lisl.somma_etichette(BASE + "NA9"), lisl.LIMITE)
        self.assertGreater(lisl.somma_etichette(BASE + "NA10"), lisl.LIMITE)

    def test_riferimento_e_senza_disegno(self):
        t = {"item_code": "ABC", "ordine": "1", "linea": "2", "spedizione": "3"}
        self.assertEqual(lisl.riferimento(t, {"disegno": "D 1", "marca": "7"}), "ABC_D1_7")
        self.assertEqual(lisl.riferimento(dict(t, senza_disegno=True), {"marca": "7"}), "ABC_1-2-3_7")

    def test_controlli(self):
        _, p = lisl.controlla({}, [{"marca": "1", "qta": "x"}])
        testi = " ".join(x["testo"] for x in p)
        for atteso in ("Item code", "descrizione", "non numerica", "nessun collo"):
            self.assertIn(atteso, testi)


if __name__ == "__main__":
    unittest.main()
