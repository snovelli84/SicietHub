import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from costi import dati, volume

# conto, anno, mese, intero, fino_a_oggi (30/6), nel_periodo (solo marzo)
LETTO = dict(
    conti={"06051010": ("MANUTENZIONI AUTOMEZZI", False, "GENERALE"), "06203000": ("IRES ESERCIZIO", False, "GENERALE")},
    classi={"0605": "MANUTENZIONI E RIPARAZIONI", "0620": "IMPOSTE SUL REDDITO"},
    saldi=[("06051010", 2025, 3, 1000.0, 1000.0, 1000.0), ("06051010", 2025, 11, 500.0, 0.0, 0.0), ("06051010", 2026, 3, 1200.0, 1200.0, 1200.0),
           ("06203000", 2025, 12, 9000.0, 0.0, 0.0), ("06011000", 2025, 3, 77777.0, 77777.0, 77777.0)],
    chiusi=[2025])


class Prove(unittest.TestCase):
    def costruisci(self, periodo, imposte, anni=(2026, 2025)):
        return dati.costruisci(LETTO, list(anni), periodo, imposte, {2025: dict(valore=100000.0)}, date(2026, 6, 30))

    def test_anno_intero_e_stesso_periodo(self):
        self.assertEqual(self.costruisci("intero", True)["totale"], {2026: 1200.0, 2025: 10500.0})
        self.assertEqual(self.costruisci("stesso", True)["totale"], {2026: 1200.0, 2025: 1000.0})      # novembre e dicembre non c'erano ancora

    def test_periodo_predefinito_anno_in_corso_fino_a_oggi_anni_passati_interi(self):
        self.assertEqual(self.costruisci("default", True)["totale"], {2026: 1200.0, 2025: 10500.0})      # 2025 intero (con imposte di dicembre)
        self.assertEqual(self.costruisci("default", False)["totale"], {2026: 1200.0, 2025: 1500.0})

    def test_periodo_personalizzato_stessi_giorni_per_ogni_anno(self):
        self.assertEqual(self.costruisci("custom", True)["totale"], {2026: 1200.0, 2025: 1000.0})

    def test_senza_imposte_toglie_solo_la_classe_0620(self):
        r = self.costruisci("intero", False)
        self.assertEqual(r["totale"][2025], 1500.0)
        self.assertTrue(next(c for c in r["classi"] if c["codice"] == "0620")["imposte"])

    def test_i_conti_senza_nota_generale_non_entrano(self):
        r = self.costruisci("intero", True)
        self.assertNotIn("06011000", [c["conto"] for cl in r["classi"] for c in cl["conti"]])

    def test_incidenza_sul_volume_d_affari_dell_anno_intero(self):
        r = self.costruisci("stesso", False)
        self.assertEqual(r["incidenza"][2025], 1.5)            # 1.500 / 100.000, anche se il periodo mostrato è parziale
        self.assertIsNone(r["incidenza"][2026])                # volume non inserito

    def test_mensile_senza_imposte(self):
        m = self.costruisci("intero", True)["mensile"]
        self.assertEqual(m[2025][2], 1000.0)
        self.assertEqual(m[2025][11], 0.0)                     # le imposte di dicembre non schiacciano il grafico

    def test_conti_senza_movimenti_negli_anni_scelti_non_si_mostrano(self):
        r = dati.costruisci(LETTO, [2026], "intero", True, {}, date(2026, 6, 30))
        self.assertEqual([c["conto"] for cl in r["classi"] for c in cl["conti"]], ["06051010"])

    def test_volume_d_affari_inserito_a_mano_e_registro(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            volume.FILE, volume.REGISTRO = t / "v.json", t / "r.jsonl"
            antes = volume.tutti().get(2024, {}).get("valore")
            volume.imposta(2026, 21000000, "stima", "Simone Novelli")
            self.assertEqual(volume.tutti()[2026]["valore"], 21000000.0)
            self.assertEqual(volume.tutti().get(2024, {}).get("valore"), antes)     # gli altri anni restano quelli dell'Excel
            self.assertIn("Simone Novelli", (t / "r.jsonl").read_text())
            with self.assertRaises(ValueError):
                volume.imposta(1999, 1, "", "x")

    def test_volume_excel_2008_2025(self):
        v = volume.tutti()
        self.assertEqual((v[2024]["valore"], v[2025]["valore"], v[2008]["valore"]), (15243529.0, 19740570.0, 5202345.0))


if __name__ == "__main__":
    unittest.main()
