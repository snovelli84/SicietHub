import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import spedisci as S

PEZZI = {"A": {"qta": 2, "approvata": 1, "peso": 10, "desc_en": "a<b", "um": "pz"}}
ORD = {"id": "o", "po": "123", "linea": "4", "item_code": "X"}


def stato(q, prova=False):
    return {"commessa": "S1", "cliente": "PEG", "prova": prova, "ordini": [ORD], "container": [{"id": "c"}],
            "pallet": [{"id": "p", "ordine": "o", "container": "c", "righe": [{"codice": "A", "qta": q}]}]}


class Prove(unittest.TestCase):
    def test_solo_approvati_e_numerazione(self):
        with self.assertRaises(ValueError):
            S.salva({}, stato("2"), PEZZI)
        n = S.salva({}, stato("1"), PEZZI)
        self.assertEqual((n["pallet"][0]["numero"], n["container"][0]["pl"]), ("123_4_01", "123_4_001"))
        # sciolto il pallet, il numero non si riusa
        m = S.salva(n, stato("2", prova=True), PEZZI)
        self.assertEqual(m["pallet"][0]["numero"], "123_4_02")

    def test_sfusi(self):
        s = stato("1", prova=True)
        s["container"][0]["righe"] = [{"codice": "A", "qta": "1", "ordine": "o"}]
        n = S.salva({}, s, PEZZI)
        self.assertIn("Loose", S.packing_list(n, "c", PEZZI))
        self.assertNotIn("numero", n["container"][0])
        self.assertEqual(S.lisl_da(n, "o", PEZZI)["righe"][-1]["imballo"], "UNPACKED")
        s["container"][0]["righe"][0]["qta"] = "2"
        with self.assertRaises(ValueError):
            S.salva({}, s, PEZZI)

    def test_documenti(self):
        n = S.salva({}, stato("1"), PEZZI)
        doc = S.packing_list(n, "c", PEZZI)
        self.assertIn("PEG", doc)
        self.assertIn("a&lt;b", doc)
        n["cliente"] = "Nuovo Pignone S.r.l."
        self.assertNotIn(">Customer<", S.content_list(n, "p", PEZZI))


if __name__ == "__main__":
    unittest.main()
