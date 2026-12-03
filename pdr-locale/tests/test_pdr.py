import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server as S  # noqa: E402


class PDR(unittest.TestCase):
    def test_pagina_senza_password(self):
        h = S.pagina()
        self.assertIn('api:"/api",', h)
        self.assertNotIn('id="pwd"', h)
        self.assertNotIn('$("pwd")', h)

    def test_archivio(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "pdr.db"
            v = [dict(tipo="evt", chiave="1", dati={"titolo": "x"})]
            S.A.salva(v, "Prova", "", db)
            self.assertEqual(S.A.leggi(0, db)[0]["dati"], {"titolo": "x"})
            S.A.salva(v, "Prova", "", db)
            self.assertTrue(list((Path(d) / "copie").glob("pdr-*.db")))
            with self.assertRaises(ValueError):
                S.A.salva([dict(tipo="mensile", chiave="1", dati={})], "Prova", "", db)


if __name__ == "__main__":
    unittest.main()
