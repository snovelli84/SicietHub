"""Test del registro delle autorizzazioni (database temporaneo)."""
import sys, tempfile, unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pagamenti import decisioni as DEC  # noqa: E402


def fattura(fid=1, da_pagare=1000.0, giorni=40, bloccata=False):
    return dict(id=fid, fornitore="Fornitore Uno", fornitore_codice="F1", numero="000100", numero_fornitore="A-10", data="2026-11-10",
                da_pagare=da_pagare, scadenza="2027-01-10", giorni_alla_scadenza=giorni, scadenza_sospetta=False, bloccata_mago=bloccata,
                commesse=[dict(commessa="S1001", descrizione="Uno", responsabile="BENNI ROBERTO", capo=True, imponibile=700.0),
                          dict(commessa="S2000", descrizione="Due", responsabile="DESSÌ ALESSANDRO", capo=True, imponibile=300.0)])


class Decisioni(unittest.TestCase):
    def setUp(self):
        DEC.DB = Path(tempfile.mkdtemp()) / "decisioni.db"

    def st(self, f):
        return DEC.stato(f, DEC.attive(), DEC.ultime_azioni_amm(), 500)

    def test_permessi_e_motivi(self):
        f = fattura()
        with self.assertRaises(PermissionError):
            DEC.decidi(f, "S1001", "autorizzata", "", "", "DESSÌ ALESSANDRO", "t")          # non è sua
        with self.assertRaises(ValueError):
            DEC.decidi(f, "S1001", "non_autorizzata", "", "", "BENNI ROBERTO", "t")         # motivo obbligatorio
        with self.assertRaises(ValueError):
            DEC.decidi(f, "S1001", "non_autorizzata", "Altro", "", "BENNI ROBERTO", "t")    # con Altro serve la nota
        self.assertEqual(DEC.stato(fattura(da_pagare=100), {}, {}, 500), "sotto_soglia")

    def test_riassegna_il_capo_di_una_commessa(self):
        validi = {"BENNI ROBERTO", "PICCIOLINI VINCENZO", "Amministrazione"}
        DEC.riassegna("S1001", "PICCIOLINI VINCENZO", validi, "BENNI ROBERTO", "ex capo", "Vincenzo Picciolini", "t")
        f = DEC.applica_riassegnazioni([fattura()])[0]
        q = f["commesse"][0]
        self.assertEqual((q["responsabile"], q["responsabile_mago"], q["riassegnata"]), ("PICCIOLINI VINCENZO", "BENNI ROBERTO", True))
        self.assertEqual(f["responsabili"], ["DESSÌ ALESSANDRO", "PICCIOLINI VINCENZO"])
        DEC.decidi(f, "S1001", "autorizzata", "", "", "PICCIOLINI VINCENZO", "t")      # ora spetta a lui
        with self.assertRaises(PermissionError):
            DEC.decidi(f, "S1001", "autorizzata", "", "", "BENNI ROBERTO", "t")
        with self.assertRaises(ValueError):
            DEC.riassegna("S1001", "NESSUNO", validi, "BENNI ROBERTO", "", "x", "t")
        DEC.riassegna("S1001", "BENNI ROBERTO", validi, "BENNI ROBERTO", "", "x", "t")  # torna quello di Mago
        self.assertNotIn("riassegnata", DEC.applica_riassegnazioni([fattura()])[0]["commesse"][0])

    def test_percorso_completo(self):
        f = fattura()
        self.assertEqual(self.st(f), "da_valutare")
        self.assertTrue(DEC.decidi(f, "S1001", "autorizzata", "", "", "BENNI ROBERTO", "t"))
        self.assertFalse(DEC.decidi(f, "S1001", "autorizzata", "", "", "BENNI ROBERTO", "t"))   # doppio clic: ignorato
        self.assertEqual(self.st(f), "parziale")
        DEC.decidi(f, "S2000", "non_autorizzata", "Materiale non ricevuto", "manca un collo", "DESSÌ ALESSANDRO", "t")
        self.assertEqual(self.st(f), "da_bloccare")
        mail = DEC.registro_mail()
        self.assertEqual((mail[0]["destinatario"], mail[0]["tipo"], mail[0]["inviata"]), ("amministrazione@siciet.it", "non_autorizzata", 0))
        self.assertIn("Materiale non ricevuto", mail[0]["corpo"])
        self.assertEqual(self.st(fattura(bloccata=True)), "bloccata_in_mago")            # blocco messo in Mago
        with self.assertRaises(PermissionError):
            DEC.azione_amministrazione(1, "risolta", "", "BENNI ROBERTO", "t")
        DEC.azione_amministrazione(1, "risolta", "nota di credito ricevuta", "Amministrazione", "t")
        self.assertEqual(self.st(f), "risolta")
        DEC.decidi(f, "S2000", "autorizzata", "", "", "DESSÌ ALESSANDRO", "t")             # cambia idea: resta lo storico
        self.assertEqual(self.st(f), "autorizzata")
        self.assertEqual(len(DEC.storico(1)["decisioni"]), 3)

    def test_solleciti(self):
        self.assertEqual(DEC.solleciti([fattura(1, giorni=40)], 500), 0)                  # lontana: niente
        self.assertEqual(DEC.solleciti([fattura(1, giorni=-3)], 500), 0)                  # scaduta: niente
        self.assertEqual(DEC.solleciti([fattura(1, giorni=14), fattura(2, giorni=10)], 500), 2)   # una mail per capo, non per fattura
        mail = DEC.registro_mail()
        self.assertEqual(sorted(m["destinatario"] for m in mail), ["BENNI ROBERTO (indirizzo da AD)", "DESSÌ ALESSANDRO (indirizzo da AD)"])
        self.assertIn("2 fatture fornitori", mail[0]["corpo"])
        self.assertEqual(DEC.solleciti([fattura(1, giorni=14)], 500), 0)                  # una sola volta
        self.assertEqual(DEC.solleciti([fattura(1, giorni=6)], 500), 2)                   # promemoria a 7 giorni
        self.assertEqual(DEC.solleciti([fattura(1, giorni=5)], 500), 0)
        self.assertEqual(DEC.solleciti([fattura(3, giorni=3)], 500), 2)                   # già stretta: un solo avviso
        self.assertEqual(DEC.solleciti([fattura(3, giorni=2)], 500), 0)

    def test_solleciti_non_per_decise_o_sotto_soglia(self):
        f = fattura(1, giorni=10)
        DEC.decidi(f, "S1001", "autorizzata", "", "", "BENNI ROBERTO", "t")
        self.assertEqual(DEC.solleciti([f], 500), 1)                                       # solo Dessì deve ancora confermare
        self.assertEqual(DEC.solleciti([fattura(4, da_pagare=100, giorni=10)], 500), 0)


if __name__ == "__main__":
    unittest.main()
