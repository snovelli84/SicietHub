import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio as A      # noqa: E402
import cartellini as C    # noqa: E402
import incrocio as I      # noqa: E402

TESTO = """PAGINE: 1
--- pagina 1
Cartellino
Sede : X Dipendente : Rossi
Badge : 00000000000000000012
Mario Codice Dip. : Cod. Fisc. :
Do 01/11/2026 Festa
Lu 02/11/2026 08:00 12:00
13:00 17:00
08:00 08:00 Ma 03/11/2026 08:00
Me 04/11/2026
Sa 07/11/2026 08:00 11:30
03:30
Totale Ore Straordinarie :
11:30
Data di Stampa : 03/12/2026 11:45 1
"""


class HR(unittest.TestCase):
    def test_lettura_e_prospetto(self):
        c = C.leggi(TESTO)
        p = c["persone"][0]
        self.assertEqual((c["mese"], p["badge"], p["cognome"], p["nome"]), ("2026-11", "12", "Rossi", "Mario"))
        self.assertEqual(p["giorni"]["2026-11-02"]["timbrature"], ["08:00", "12:00", "13:00", "17:00"])
        self.assertEqual((p["giorni"]["2026-11-02"]["minuti"], p["totale_stampato"]), (480, 690))
        self.assertEqual(p["giorni"]["2026-11-07"]["timbrature"], ["08:00", "11:30"])
        r = I.prospetto(c, {"12": dict(codici=["7"])}, {("7", "2026-11-02"): 8}, {})[0]
        self.assertEqual(r["conta"], {"ok": 1, "incompleta": 1, "scoperto": 1})
        self.assertFalse(r["lettura_dubbia"])
        r = I.prospetto(c, {"12": dict(codici=[], amministrativo=True)}, {}, {"12|2026-11-04": dict(causale="Ferie")})[0]
        self.assertEqual(r["conta"], {"ok": 1, "incompleta": 1, "giustificato": 1})

    def test_abbinamento(self):
        mago = {"7": "ROSSI MARIO", "8": "Mario Rossi", "9": "ROSSI MARIA"}
        self.assertEqual(I.abbina(dict(cognome="Rossi", nome="Mario"), mago), ["7", "8"])

    def test_causali(self):
        with tempfile.TemporaryDirectory() as d:
            A.DATI = Path(d)
            A.salva_causale("12", "2026-11-04", "Ferie", "x", "Prova", "")
            self.assertEqual(A.causali()["12|2026-11-04"]["causale"], "Ferie")
            A.salva_causale("12", "2026-11-04", "", "", "Prova", "")
            self.assertEqual(A.causali(), {})
            with self.assertRaises(ValueError):
                A.salva_causale("12", "2026-11-04", "Inventata", "", "Prova", "")


if __name__ == "__main__":
    unittest.main()
