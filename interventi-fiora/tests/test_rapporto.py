import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio as A  # noqa: E402
import rapportino  # noqa: E402

PNG = "data:image/png;base64,iVBORw0KGgo="


class Rapporto(unittest.TestCase):
    def setUp(self):
        self.db = str(Path(tempfile.mkdtemp()) / "t.db")
        A.DATI = Path(tempfile.mkdtemp())
        self.o = A.crea({"odl": "912990185", "comune": "Orbetello", "impianto": "Sp6", "intervento": "Guasto", "priorita": "FEM2"}, "t", self.db)

    def _rapporto(self, **k):
        d = dict(data="2026-12-07", ora_inizio="16:52", ora_fine="17:06", n_operatori=2, caposquadra="Bartolini", secondo_tecnico="Hernandez", mezzo="Furgone",
                 attivita="Riposizionata sim", esito="Guasto risolto", firmatario="Bartolini S.", firma=PNG, lat=42.43967, lon=11.21765)
        d.update(k)
        return A.nuovo_rapporto(self.o["id"], d, "Bartolini", "adf:b", self.db)

    def test_campi_del_modulo_adf(self):
        rid = self._rapporto()
        r = A.rapporti_di(self.o["id"], self.db)[0]
        self.assertEqual((r["ore"], r["esito"], r["mezzo"], r["n_operatori"], r["ha_firma"]), (0.23, "Guasto risolto", "Furgone", 2, True))
        o = A.leggi(self.o["id"], self.db)
        self.assertEqual((o["stato"], o["coordinate"], o["misto"]), ("Completato", "42.43967,11.21765", 0))   # l'esito chiude, la posizione resta sull'impianto
        self.assertIn("Riposizionata sim", rapportino.pagina(rid, self.db))

    def test_misto_e_esiti(self):
        self._rapporto(esito="Necessita ulteriore intervento", misto=1)
        o = A.leggi(self.o["id"], self.db)
        self.assertEqual((o["stato"], o["misto"]), ("In corso", 1))
        with self.assertRaises(ValueError):
            self._rapporto(esito="boh")
        with self.assertRaises(ValueError):
            self._rapporto(firma="data:text/html;base64,AAAA")
        with self.assertRaises(ValueError):
            self._rapporto(ora_fine="25:00")

    def test_coordinate_a_mano(self):
        A.modifica(self.o["id"], {"coordinate": "42.4, 11.2"}, "t", self.db)
        self.assertEqual(A.leggi(self.o["id"], self.db)["coordinate"], "42.4,11.2")
        with self.assertRaises(ValueError):
            A.modifica(self.o["id"], {"coordinate": "Orbetello"}, "t", self.db)


if __name__ == "__main__":
    unittest.main()
