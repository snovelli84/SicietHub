"""Prova dell'esportazione per ARIA e dello strumento Open WebUI sui dati di prova (SQLite)."""
import json, sys, tempfile, unittest
from datetime import date, datetime
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R)); sys.path.insert(0, str(R / "tests")); sys.path.insert(0, str(R / "servizio/aria"))
import test_sql as T  # noqa: E402
from pipeline import esporta_ia  # noqa: E402
import commesse_tool  # noqa: E402


class IaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = T.S.leggi(T.db(), T.CFG)
        com, _ = T.S.costruisci(raw, T.CFG, {}, oggi=date(2026, 11, 30))
        fre = T.S.freschezza(raw, T.CFG, datetime(2026, 11, 30, 12, 0))
        cls.dir = tempfile.mkdtemp()
        esporta_ia.esporta(com, T.CFG, "2026-11-30T12:00:00", fre, cls.dir)
        cls.t = commesse_tool.Tools(); cls.t.valves.cartella_dati = cls.dir

    def test_file(self):
        d = json.load(open(Path(self.dir) / "commesse.json", encoding="utf-8"))
        self.assertEqual(len(d["commesse"]), 5); self.assertIn("freschezza", d)
        self.assertIn("MLC %", (Path(self.dir) / "dizionario.md").read_text(encoding="utf-8"))

    def test_strumenti(self):
        self.assertIn("S1002", self.t.cerca_commesse(testo="residuo"))
        dett = self.t.dettaglio_commessa("s1001")
        self.assertIn("Nota di credito", dett); self.assertIn("1.126,00 €", dett)
        self.assertIn("non trovata", self.t.dettaglio_commessa("S9999"))
        self.assertIn("ricavi", self.t.riepilogo_azienda(stato="Aperta"))
        self.assertIn("DESSI", self.t.riepilogo_per_capo())
        self.assertIn("da attenzionare", self.t.commesse_critiche())
        self.assertIn("Estrazione da Mago", self.t.stato_dati())
        self.assertIn("Perimetro", self.t.dizionario())


if __name__ == "__main__":
    unittest.main()
