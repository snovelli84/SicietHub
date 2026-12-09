import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio  # noqa: E402
import scadenze  # noqa: E402


class Scadenze(unittest.TestCase):
    def setUp(self):
        self.db = str(Path(tempfile.mkdtemp()) / "t.db")

    def test_fem2_come_nell_esempio_del_tecnico(self):
        s = scadenze.calcola(dict(priorita="FEM2", ricevuto_il="2026-12-10 12:10"), datetime(2026, 12, 10, 12, 10))
        self.assertEqual(s["scadenza"], "2026-12-12 00:10")

    def test_tempi_per_priorita(self):
        for p, ore in (("FEM1", 3), ("FEM3", 120), ("FEM4", 240)):
            s = scadenze.calcola(dict(priorita=p, ricevuto_il="2026-12-10 00:00"), datetime(2026, 12, 10))
            self.assertEqual(s["residuo_ore"], ore)
        self.assertEqual(scadenze.calcola(dict(priorita="FEM1", ricevuto_il="2026-12-10 00:00"), datetime(2026, 12, 10))["obiettivo"], "2026-12-10 12:00")

    def test_livelli(self):
        o = dict(priorita="FEM2", ricevuto_il="2026-12-10 00:00")
        liv = lambda h: scadenze.calcola(o, datetime(2026, 12, 10) + __import__("datetime").timedelta(hours=h))["livello"]
        self.assertEqual([liv(1), liv(20), liv(30), liv(37)], ["in_regola", "in_scadenza", "urgente", "scaduto"])
        self.assertEqual(scadenze.calcola(dict(o, stato="Completato"), datetime(2027, 1, 1))["livello"], "chiuso")

    def test_nsla_e_priorita_vecchie(self):
        s = scadenze.calcola(dict(priorita="NSLA", data_fine_esecuzione="2026-12-12"), datetime(2026, 12, 12, 20))
        self.assertEqual((s["scadenza"], s["livello"]), ("2026-12-12 23:59", "urgente"))
        self.assertIsNone(scadenze.calcola(dict(priorita="Standard", ricevuto_il="2026-12-10 00:00")))

    def test_crea_mette_l_ora_e_gli_avvisi_partono_una_volta(self):
        o = archivio.crea({"odl": "912000001", "priorita": "FEM1", "ricevuto_il": "2026-12-09T12:00"}, "t", self.db)
        self.assertEqual(o["ricevuto_il"], "2026-12-09 12:00")
        self.assertEqual(archivio.crea({"odl": "912000002", "priorita": "FEM3"}, "t", self.db)["ricevuto_il"][:4], "2026")
        quando = datetime(2026, 12, 9, 14, 40)
        da = archivio.scadenze_da_avvisare(self.db, quando)
        self.assertEqual([(d["odl"], lv) for d, lv in da], [("912000001", "urgente")])
        archivio.avviso_inviato(da[0][0]["id"], "urgente", self.db)
        self.assertEqual(archivio.scadenze_da_avvisare(self.db, quando), [])
        self.assertEqual([lv for _, lv in archivio.scadenze_da_avvisare(self.db, datetime(2026, 12, 9, 16))], ["scaduto"])


if __name__ == "__main__":
    unittest.main()
