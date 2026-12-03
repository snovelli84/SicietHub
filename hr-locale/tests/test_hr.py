import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio as A      # noqa: E402
import cartellini as C    # noqa: E402
import riepilogo as R  # noqa: E402
import timbrature as T  # noqa: E402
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
    def test_lettura(self):
        c = C.leggi(TESTO)
        p = c["persone"][0]
        self.assertEqual((c["mese"], p["badge"], p["cognome"], p["nome"]), ("2026-11", "12", "Rossi", "Mario"))
        self.assertEqual(p["giorni"]["2026-11-02"]["timbrature"], ["08:00", "12:00", "13:00", "17:00"])
        self.assertEqual((p["giorni"]["2026-11-02"]["minuti"], p["totale_stampato"]), (480, 690))
        self.assertEqual(p["giorni"]["2026-11-07"]["timbrature"], ["08:00", "11:30"])

    def test_controllo(self):
        c = C.leggi(TESTO)
        ore = {("7", "2026-11-02"): 8}
        fai = lambda cart, cfg, causali={}, **k: I.prospetto("2026-11", c["persone"], cart, {"12": cfg}, ore, causali, oggi="2026-11-05", **k)[0]
        r = fai(c, dict(codici=["7"]))
        self.assertEqual(r["conta"], {"ok": 1, "rapportino": 2, "timbratura": 2})
        # durante il mese, senza cartellino: solo i rapportini
        self.assertEqual(fai(None, dict(codici=["7"]))["conta"], {"ok": 1, "rapportino": 2})
        r = fai(c, dict(codici=[], amministrativo=True), {"12|2026-11-04": dict(causale="Ferie")})
        self.assertEqual(r["conta"], {"ok": 1, "timbratura": 1, "giustificato": 1})
        self.assertIn("2026-04-06", I.festivita(2026))

    def test_quali_timbrature_mancano(self):
        a = lambda *t, **k: T.analizza(list(t), **k)
        self.assertEqual(a("12:02", "13:28", "17:33"), (True, "manca l'entrata del mattino"))
        self.assertEqual(a("07:55", "13:28", "17:33"), (True, "manca l'uscita per la pausa"))
        self.assertEqual(a("07:55", "12:31", "17:33"), (True, "manca il rientro dalla pausa"))
        self.assertEqual(a("07:55", "12:31", "13:29"), (True, "manca l'uscita della sera"))
        self.assertEqual(a("12:30", "13:30"), (True, "manca l'entrata del mattino e l'uscita della sera"))
        self.assertEqual(a("07:58", "17:20"), (True, "pausa non timbrata"))
        self.assertEqual(a("07:58", "12:30"), (False, ""))                      # mezza giornata
        self.assertEqual(a("13:30", "17:15"), (False, ""))
        self.assertEqual(a("07:58"), (True, "c'è solo l'entrata del mattino"))
        self.assertEqual(a("07:58", "07:59", "12:30", "13:30", "17:15"), (False, "timbratura ripetuta alle 07:59"))

    def test_ore_dalle_timbrature(self):
        self.assertEqual(T.ore(["12:02", "13:28", "17:33"]), (245, 487))        # il pomeriggio è certo
        self.assertEqual(T.ore(["08:00", "12:00", "13:30", "17:30"]), (480, None))
        self.assertEqual(T.ore(["08:00", "17:30"]), (0, 480))
        self.assertEqual(T.ore(["08:00", "12:00"]), (240, None))
        self.assertEqual(T.ore(["08:00"]), (0, None))
        self.assertEqual(T.ipotesi(["06:53", "18:12"]), "se pausa 12:00–13:30")
        self.assertEqual(T.ipotesi(["12:02", "13:28", "17:33"]), "se entrata alle 8:00")

    def test_solo_chi_ha_lavorato(self):
        c = C.leggi(TESTO)
        self.assertEqual(len(I.attivi(c, {}, {})), 1)                           # ha timbrature
        for g in c["persone"][0]["giorni"].values():
            g["timbrature"] = []
        self.assertEqual(I.attivi(c, {"12": dict(codici=["7"])}, {}), [])
        self.assertEqual(len(I.attivi(c, {"12": dict(codici=["7"])}, {("7", "2026-11-02"): 8})), 1)

    def test_riepilogo_excel(self):
        self.assertEqual([R.valore("6/P"), R.valore("F"), R.valore("2,5/F"), R.valore(8.0), R.valore("0/m")],
                         [(6.0, "P"), (0.0, "F"), (2.5, "F"), (8.0, ""), (0.0, "M")])
        riga = lambda ore, sigla="": dict(ore=ore, sigla=sigla, commesse=[])
        excel = dict(persone={"ROSSI MARIO": dict(gruppo="A", giorni={"2026-11-04": riga(0, "F"), "2026-11-02": riga(7)}),
                              "BIANCHI ANNA": dict(gruppo="B", giorni={"2026-11-02": riga(8)})})
        c = C.leggi(TESTO)
        out = I.prospetto("2026-11", c["persone"], c, {"12": dict(codici=["7"])}, {("7", "2026-11-02"): 8}, {}, excel, oggi="2026-11-05")
        self.assertEqual(len(out), 1)                       # chi è solo nell'Excel non entra
        self.assertEqual((out[0]["conta"]["giustificato"], out[0]["conta"]["diff"]), (1, 1))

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
