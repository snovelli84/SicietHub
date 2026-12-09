import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio as A

VOCI = [
    dict(codice="FWAF0105013", descrizione="Trasferta A/R", um="a corpo", prezzo=109.73, sconto1=0.15, sconto2=0),
    dict(codice="FWAF01030SI", descrizione="Sviluppatore software", um="h", prezzo=50.06, sconto1=0, sconto2=0),
    dict(codice="FWAF0103001", descrizione="Operaio elettricista", um="h", prezzo=34.25, sconto1=0, sconto2=0),
    dict(codice="FWAF1804006", descrizione="Verifica strumento", um="cad.", prezzo=138.86, sconto1=0.15, sconto2=0),
    dict(codice="WAF025161c", descrizione="Guaina spiralata", um="m", prezzo=9.35, sconto1=0.15, sconto2=0),
]


class Interventi(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.db = d / "t.db"
        A.DATI = d
        A.carica_prezzario(VOCI, "test", db=self.db)

    def nuovo(self, odl="911986858"):
        return A.crea(dict(odl=odl, oda="4206464691", data_richiesta="2026-03-18", comune="Scansano", impianto="NODO AIONE", intervento="Ripristino misuratori"), "t", self.db)

    def test_apertura_e_posizione(self):
        a = self.nuovo("911000001")
        b = self.nuovo("911000002")
        self.assertEqual((a["pos"], b["pos"]), ("0001", "0002"))
        self.assertEqual(a["stato"], "Da eseguire")

    def test_odl_doppio_o_non_valido(self):
        self.nuovo()
        with self.assertRaises(ValueError):
            self.nuovo()
        with self.assertRaises(ValueError):
            A.crea(dict(odl="12"), "t", self.db)
        with self.assertRaises(ValueError):
            A.crea(dict(odl="911000009", data_richiesta="10/03/2026"), "t", self.db)

    def test_consuntivo_dell_odl_0007_come_nell_excel(self):
        o = self.nuovo()
        righe = [dict(data="2026-04-09", codice="FWAF0105013", quantita=1), dict(codice="FWAF01030SI", quantita=6),
                 dict(codice="FWAF0103001", quantita=6),
                 dict(materiale=True, descrizione="Connettore circolare RS PRO", um="cad.", quantita=1, prezzo=93.64),
                 dict(data="2026-04-13", codice="FWAF0105013", quantita=1), dict(codice="FWAF1804006", quantita=2), dict(codice="WAF025161c", quantita=20)]
        r = A.salva_righe(o["id"], righe, "t", self.db)
        self.assertAlmostEqual(r["totale_netto"], 1205.8676, places=4)
        self.assertAlmostEqual(r["totale_lordo"], 1308.4946, places=4)
        self.assertAlmostEqual(r["righe"][3]["netto_unitario"], 118.4546, places=4)     # 93,64 + 10% + 15%

    def test_il_prezzo_viene_dal_prezzario_non_dal_browser(self):
        o = self.nuovo()
        r = A.salva_righe(o["id"], [dict(codice="FWAF01030SI", quantita=2, prezzo=1, sconto1=0.9, descrizione="x")], "t", self.db)
        self.assertEqual(r["righe"][0]["prezzo"], 50.06)
        self.assertAlmostEqual(r["totale_netto"], 100.12)
        with self.assertRaises(ValueError):
            A.salva_righe(o["id"], [dict(codice="NONESISTE", quantita=1)], "t", self.db)

    def test_numero_consuntivo_progressivo_senza_buchi(self):
        a, b = self.nuovo("911000001"), self.nuovo("911000002")
        with self.assertRaises(ValueError):
            A.emetti(a["id"], "t", self.db)                      # senza righe
        for o in (a, b):
            A.salva_righe(o["id"], [dict(codice="FWAF01030SI", quantita=1)], "t", self.db)
        self.assertEqual(A.emetti(b["id"], "t", self.db)["n_consuntivo"], 1)
        self.assertEqual(A.emetti(a["id"], "t", self.db)["n_consuntivo"], 2)
        self.assertEqual(A.emetti(a["id"], "t", self.db)["n_consuntivo"], 2)     # già emesso: non cambia
        with self.assertRaises(ValueError):
            A.elimina(a["id"], "t", self.db)

    def test_importo_sal_e_delta(self):
        o = self.nuovo()
        A.modifica(o["id"], dict(importo_precedente="7943,00", importo_sal=7574.286), "t", self.db)
        e = [x for x in A.elenco(self.db) if x["id"] == o["id"]][0]
        self.assertAlmostEqual(e["importo"], 7943.0)
        self.assertAlmostEqual(e["delta"], 7574.286 - 7943.0)

    def test_allegati(self):
        o = self.nuovo()
        i = A.aggiungi_allegato(o["id"], "../../etc/relazione tecnico.pdf", b"%PDF-1.4 prova", "t", db=self.db)
        a, f = A.allegato(i, self.db)
        self.assertEqual(a["nome"], "relazione tecnico.pdf")
        self.assertTrue(f.is_file() and str(f).startswith(str(A.DATI)))
        with self.assertRaises(ValueError):
            A.aggiungi_allegato(o["id"], "virus.exe", b"x", "t", db=self.db)
        with self.assertRaises(ValueError):
            A.aggiungi_allegato(o["id"], "vuoto.pdf", b"", "t", db=self.db)
        A.elimina_allegato(i, "t", self.db)
        self.assertFalse(f.exists())

    def test_commesse_separate(self):
        self.assertEqual([c["codice"] for c in A.commesse(self.db)], ["S1941", "S1856", "S2057"])
        o = A.crea(dict(odl="911000777", commessa="S1856"), "t", self.db)
        self.assertEqual(o["pos"], "0001")                                 # la numerazione riparte per ogni commessa
        self.assertEqual([x["odl"] for x in A.elenco(self.db, "S1856")], ["911000777"])
        self.assertEqual(A.cerca_prezzario("", db=self.db, commessa="S1856"), [])   # prezzario proprio, ancora vuoto
        with self.assertRaises(ValueError):
            A.salva_righe(o["id"], [dict(codice="FWAF0105013", quantita=1)], "t", self.db)
        A.carica_prezzario(VOCI[:1], "s1856", db=self.db, commessa="S1856")
        self.assertEqual(len(A.salva_righe(o["id"], [dict(codice=VOCI[0]["codice"], quantita=1)], "t", self.db)["righe"]), 1)
        with self.assertRaises(ValueError):
            A.crea(dict(odl="911000778", commessa="S9999"), "t", self.db)

    def test_ricerca_prezzario_e_preferiti(self):
        self.assertEqual([v["codice"] for v in A.cerca_prezzario("trasferta", db=self.db)], ["FWAF0105013"])
        A.preferito("WAF025161c", True, "t", self.db)
        self.assertEqual(A.cerca_prezzario("", db=self.db)[0]["codice"], "WAF025161c")
        self.assertEqual([v["codice"] for v in A.cerca_prezzario("", solo_preferiti=True, db=self.db)], ["WAF025161c"])
        A.carica_prezzario(VOCI, "nuovo", db=self.db)                  # il ricaricamento non perde i preferiti
        self.assertEqual([v["codice"] for v in A.cerca_prezzario("", solo_preferiti=True, db=self.db)], ["WAF025161c"])


if __name__ == "__main__":
    unittest.main()
