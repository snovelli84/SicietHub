import unittest
from pagamenti import cassa

CF = dict(incassi=10000, pagamenti_fornitori=3000, personale=2000, incassi_previsti=5000, pagamenti_previsti=1500,
          saldo=5000, saldo_previsto=8500, scaduto_clienti=1000)


class TestCassa(unittest.TestCase):
    def test_ok(self):
        r = cassa.valuta(CF, 1200)
        self.assertEqual((r["esito"], r["cassa"], r["dopo"], r["altri_pagamenti"]), ("ok", 5000, 3800, 300))

    def test_attesa_se_la_cassa_non_basta_ma_gli_incassi_in_arrivo_si(self):
        cf = dict(CF, saldo=500, saldo_previsto=4000)
        self.assertEqual(cassa.valuta(cf, 1200)["esito"], "attesa")

    def test_no_se_nemmeno_con_gli_incassi_in_arrivo(self):
        cf = dict(CF, saldo=-200, saldo_previsto=-1700)
        self.assertEqual(cassa.valuta(cf, 1500)["esito"], "no")

    def test_senza_dati(self):
        self.assertEqual(cassa.valuta(None, 100)["esito"], "nd")

    def test_applica_quota_e_note_di_credito(self):
        f = [dict(da_pagare=1000, tipo="Fattura", commesse=[dict(commessa="X1", quota=0.5), dict(commessa="", quota=0.5)]),
             dict(da_pagare=-50, tipo="Nota di credito", commesse=[dict(commessa="X1", quota=1.0)])]
        orig = cassa.carica
        cassa.carica = lambda: {"X1": CF}
        try:
            cassa.applica(f)
        finally:
            cassa.carica = orig
        self.assertEqual(f[0]["commesse"][0]["cassa"]["importo"], 500)
        self.assertEqual(f[0]["commesse"][1]["cassa"]["esito"], "nd")
        self.assertEqual(f[1]["commesse"][0]["cassa"]["esito"], "nd")


if __name__ == "__main__":
    unittest.main()
