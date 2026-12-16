import unittest
from pagamenti import documenti as D

REG = {"111": dict(soggetto=None, extra=[], incasso_cliente="RAI", incasso_nota="x")}
F = dict(id=1, fornitore_piva="111", commesse=[dict(commessa="S1845", quota=1.0)])
CL = {"S1845": dict(cliente="RAI RADIOTELEVISIONE ITALIANA SPA", fatture=[dict(nr="527", data="2026-10-31", tipo="Fattura", residuo=262568.23, giorni_ritardo=16), dict(nr="1", data="2026-01-01", tipo="Fattura", residuo=0.0)])}


class TestIncasso(unittest.TestCase):
    def test_in_attesa(self):
        c = D.condizione_incasso(F, REG, CL, {})
        self.assertTrue(c["attiva"]); self.assertFalse(c["soddisfatta"]); self.assertEqual(c["da_incassare"], 262568.23)

    def test_conta_solo_l_ultima_fattura(self):
        cl = {"S1845": dict(cliente="RAI SPA", fatture=[dict(nr="1", data="2026-01-10", tipo="Fattura", residuo=5000.0), dict(nr="2", data="2026-10-31", tipo="Fattura", residuo=0.0),
                                                        dict(nr="3", data="2026-11-30", tipo="Nota di credito", residuo=300.0)])}
        c = D.condizione_incasso(F, REG, cl, {})
        self.assertTrue(c["soddisfatta"])                          # la vecchia fattura aperta e la nota di credito non contano
        cl["S1845"]["fatture"].append(dict(nr="4", data="2026-12-01", tipo="Fattura", residuo=1000.0))
        self.assertFalse(D.condizione_incasso(F, REG, cl, {})["soddisfatta"])

    def test_incassato(self):
        cl = {"S1845": dict(cliente="RAI SPA", fatture=[dict(nr="527", data="2026-10-31", tipo="Fattura", residuo=0.0)])}
        self.assertTrue(D.condizione_incasso(F, REG, cl, {})["soddisfatta"])

    def test_altro_cliente_non_attiva(self):
        cl = {"S1845": dict(cliente="TRAINO SRL", fatture=[dict(nr="1", residuo=500.0)])}
        self.assertFalse(D.condizione_incasso(F, REG, cl, {})["attiva"])           # «RAI» non è dentro «TRAINO»

    def test_sblocco_manuale(self):
        c = D.condizione_incasso(F, REG, CL, {1: dict(chi="Simone", motivo="ok", quando="2026-12-16T10:00:00")})
        self.assertTrue(c["sbloccata"])

    def test_senza_condizione(self):
        self.assertIsNone(D.condizione_incasso(F, {"111": dict(soggetto=None, extra=[])}, CL, {}))

    def test_semaforo_rosso(self):
        f = dict(F, fornitore_piva="111", reverse_charge=True, data="2026-11-17")
        v = D.valuta(f, "autorizzata", REG, [], set(), "2026-12-16", None, D.condizione_incasso(f, REG, CL, {}))
        self.assertEqual(v["semaforo"], "rosso"); self.assertTrue(any("incasso" in m for m in v["motivi"]))


if __name__ == "__main__":
    unittest.main()
