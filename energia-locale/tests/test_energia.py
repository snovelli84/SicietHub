import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio as A      # noqa: E402
import importa_mago as M  # noqa: E402
import ponte as P         # noqa: E402
import server as S        # noqa: E402


class Archivio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "energia.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_salva_sostituisce_ed_elimina(self):
        A.salva([dict(tipo="fv", chiave="2026|11", dati={"kwh": 1})], "Prova", db=self.db)
        A.salva([dict(tipo="fv", chiave="2026|11", dati={"kwh": 2})], "Prova", db=self.db)
        self.assertEqual([v["dati"] for v in A.leggi(db=self.db)], [{"kwh": 2}])
        A.salva([dict(tipo="fv", chiave="2026|11", dati=None)], "Prova", db=self.db)
        self.assertEqual(A.leggi(db=self.db), [])
        self.assertIsNone(A.leggi(1, db=self.db)[0]["dati"])           # chi sincronizza vede l'eliminazione
        self.assertTrue(list((self.db.parent / "copie").glob("*.db")))

    def test_voce_non_valida_non_scrive_niente(self):
        with self.assertRaises(ValueError):
            A.salva([dict(tipo="fv", chiave="a", dati={}), dict(tipo="boh", chiave="b", dati={})], "x", db=self.db)
        self.assertEqual(A.leggi(db=self.db), [])


class Pagina(unittest.TestCase):
    def test_adattata_senza_cloudflare_ne_password(self):
        html = S.pagina()
        self.assertIn('api:"/api",', html)
        self.assertNotIn("workers.dev/api\",", html)
        self.assertNotIn('id="pwd" type', html)
        self.assertNotIn('getElementById("pwd")', html)


class Ponte(unittest.TestCase):
    def test_fuori_tornano_solo_le_letture(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "energia.db"
            A.salva([dict(tipo="base", chiave="letture_fv", dati={"v": []}), dict(tipo="base", chiave="flotta", dati={"v": []}),
                     dict(tipo="fv", chiave="2026|1", dati={})], "x", db=db)
            P.INVIATO = Path(d) / "inviato.json"
            self.assertEqual([v["chiave"] for v, _ in P.da_rimandare(db)], ["letture_fv"])

    def test_prima_del_passaggio_non_si_decide(self):
        self.assertIn("invAccetta=invSalvaModifica=invEsito", S.pagina(passaggio=False))
        self.assertNotIn("invAccetta=invSalvaModifica=invEsito", S.pagina(passaggio=True))


class Mago(unittest.TestCase):
    def test_proposte_e_voce(self):
        f = lambda n, d, imp, x: dict(numero=n, data=d, nota_credito=False, imponibile=imp, totale=imp * 1.22, descrizione=x)
        voci = [dict(tipo="mensile", chiave="2026|9|gas", dati=dict(anno=2026, mese=9, vettore="gas", costo=48.4, note="fattura 111")),
                dict(tipo="mensile", chiave="2026|10|elettrico", dati=dict(anno=2026, mese=10, vettore="elettrico", quantita=3000, costo=None, note="E-Distribuzione"))]
        p = M.proposte([f("111", "2026-10-19", 48.4, "GAS NATURALE"), f("222", "2026-11-18", 900.0, "ENERGIA ELETTRICA"),
                        f("333", "2026-11-18", 45.0, "ENERGIA ELETTRICA"), f("444", "2026-10-20", 50.0, "GAS NATURALE"),
                        f("555", "2027-01-15", 60.0, "GAS NATURALE")], voci)
        self.assertEqual([x["numero"] for x in p], ["222", "333", "444", "555"])      # la 111 c'è già
        self.assertEqual([bool(x["problema"]) for x in p], [False, True, True, False])
        self.assertEqual((p[3]["anno"], p[3]["mese"]), (2026, 12))
        v = M.voce_mensile(p[0], voci)["dati"]
        self.assertEqual((v["quantita"], v["costo"]), (3000, 900.0))                   # i kWh già presenti restano


class Acqua(unittest.TestCase):
    def test_bolletta_con_rateo_e_nota_di_credito(self):
        import importa_mago as M
        D, V = M.DARE, M.AVERE
        righe = [(1, "2026-01-31", "A", "05021000", V, 69.45), (1, "2026-01-31", "A", M.CONTO_ACQUA, D, 17.27),
                 (1, "2026-01-31", "A", M.DA_RICEVERE, D, 45.87),
                 (2, "2026-03-18", "B", "05021000", V, -268.83), (2, "2026-03-18", "B", M.CONTO_ACQUA, D, -161.39),
                 (3, "2026-04-01", "", "05021000", D, 69.45)]          # pagamento: non è una bolletta
        b = M.bollette_acqua(righe)
        self.assertEqual([x["numero"] for x in b], ["B", "A"])
        self.assertEqual((b[1]["imponibile"], b[1]["iva"], b[1]["totale"]), (63.14, 6.31, 69.45))
        self.assertEqual(b[0]["totale"], -268.83)


if __name__ == "__main__":
    unittest.main()
