import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio as A      # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
