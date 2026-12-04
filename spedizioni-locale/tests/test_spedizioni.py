import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.append(str(Path(__file__).resolve().parent.parent))
import deposito as D       # noqa: E402
import importa as I        # noqa: E402


class Prove(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(D, "DATI", Path(d.name))
        p.start()
        self.addCleanup(p.stop)
        D.carica_voci("S1", 1, [I.voce("Canali", "SS-SU-001", "Rect. straight duct"),
                                I.voce("Accessori", "AC-01", "nut", qta=100, pezzo=0)])
        self.sp = D.nuova_spedizione("S1", "2026-12-03", "10", "", "Prova")

    def v(self, i=0):
        return D.tutto("S1")["voci"][i]

    def test_tag_del_disegno(self):
        self.assertEqual(D.chiave("SS-SU-001"), D.chiave("SSSU1"))
        self.assertEqual(D.chiave("VCDSS01"), D.chiave("VCD1"))
        self.assertEqual(D.chiave("su 1"), "SU1")

    def test_percorso_di_un_pezzo(self):
        i = self.v()["id"]
        self.assertRaises(ValueError, D.controllo, i, "ok", "Prova")          # non ancora arrivato
        self.assertEqual(D.arrivo([i], self.sp, "Prova"), 1)
        self.assertEqual(D.arrivo([i], self.sp, "Prova"), 0)                  # non si conta due volte
        self.assertRaises(ValueError, D.controllo, i, "ko", "Prova", "", [], "rifà il fornitore")
        D.controllo(i, "ko", "Prova", "ammaccato", [], "rifà il fornitore")
        self.assertEqual(self.v()["stato"], "non conforme")
        self.assertEqual(D.arrivo([i], self.sp, "Prova"), 1)                  # torna il pezzo rifatto
        D.controllo(i, "ok", "Prova")
        self.assertEqual(self.v()["stato"], "approvato")
        D.annulla(i, "Prova")
        self.assertEqual(self.v()["stato"], "arrivato")
        self.assertRaises(ValueError, D.arrivo, [i], self.sp, "  ")

    def test_entrata_e_controllo_insieme(self):
        i = self.v()["id"]
        self.assertRaises(ValueError, D.controllo, i, "ok", "Prova", spedizione=999)
        self.assertRaises(ValueError, D.controllo, i, "ko", "Prova", "x", [], "rifà il fornitore", "bm8=", self.sp)
        self.assertEqual(self.v()["stato"], "atteso")                          # foto rifiutata: niente a metà
        D.controllo(i, "ok", "Prova", spedizione=self.sp)
        self.assertEqual((self.v()["stato"], self.v()["arrivata"]), ("approvato", 1))
        D.controllo(i, "ok", "Prova", spedizione=self.sp)
        self.assertEqual(self.v()["arrivata"], 1)
        j = self.v(1)["id"]
        D.controllo(j, "ok", "Prova", spedizione=self.sp, qta="40")
        self.assertEqual((self.v(1)["stato"], self.v(1)["arrivata"]), ("parziale", 40))

    def test_coda_senza_rete(self):
        i = self.v()["id"]
        self.assertIsNone(D.gia_ricevuta("a1"))
        D.ricevuta("a1", {"ok": True})
        self.assertEqual(D.gia_ricevuta("a1"), {"ok": True})
        D.controllo(i, "ko", "Collega", "x", [], "rifà il fornitore", spedizione=self.sp)
        with D.avvenuto(3600):                                                # fatta un'ora fa, inviata ora
            self.assertRaises(ValueError, D.controllo, i, "ok", "Prova", spedizione=self.sp)
        self.assertEqual(self.v()["stato"], "non conforme")

    def test_materiale_sfuso(self):
        i = self.v(1)["id"]
        D.arrivo([i], self.sp, "Prova", "40")
        self.assertEqual((self.v(1)["stato"], self.v(1)["arrivata"]), ("parziale", 40))
        D.arrivo([i], self.sp, "Prova")
        self.assertEqual((self.v(1)["stato"], self.v(1)["arrivata"]), ("arrivato", 100))

    def test_reimportare_non_perde_i_fatti(self):
        D.arrivo([self.v()["id"]], self.sp, "Prova")
        D.carica_voci("S1", 1, [I.voce("Canali", "SS-SU-001", "Radius elbow")])
        self.assertEqual((self.v()["stato"], self.v()["desc_it"]), ("arrivato", "Curva a raggio"))


if __name__ == "__main__":
    unittest.main()
