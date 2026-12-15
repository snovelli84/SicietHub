import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pagamenti import da_fare as D

OGGI = date(2026, 12, 15)


def fat(i, scad, resp="ORSINI ALESSANDRO", importo=100.0, sospetta=False):
    return dict(id=i, da_pagare=importo, scadenza=scad, scadenza_sospetta=sospetta, fornitore=f"Forn {i}", commesse=[dict(commessa="S1", responsabile=resp)])


def stati(F, s="da_valutare"):
    return {f["id"]: s for f in F}


class Prove(unittest.TestCase):
    def test_finestra_come_la_pagina(self):
        self.assertEqual(D.limite(date(2026, 12, 15)), date(2026, 12, 31))      # fine mese più lontana di +15 (30/12)
        self.assertEqual(D.limite(date(2026, 12, 20)), date(2027, 1, 4))        # +15 più lontano della fine mese
        self.assertEqual(D.limite(date(2026, 2, 20)), date(2026, 3, 7))

    def test_conta_solo_la_finestra_non_le_scadute(self):
        F = [fat(1, "2026-12-01"), fat(2, "2026-12-15"), fat(3, "2026-12-31"), fat(4, "2027-01-01")]
        v = D.voci(F, 0, stati(F), OGGI, {"ORSINI ALESSANDRO"})
        self.assertEqual(len(v), 1)
        self.assertTrue(v[0]["titolo"].startswith("2 fatture"))                   # oggi e il 31/12; non la scaduta né il 1° gennaio
        self.assertEqual((v[0]["urgenza"], v[0]["scadenza"]), ("alta", "2026-12-15"))

    def test_confermate_soglia_e_sospette_non_contano(self):
        F = [fat(1, "2026-12-20"), fat(2, "2026-12-20", importo=5.0), fat(3, "2026-12-20", sospetta=True), fat(4, "2026-12-20")]
        s = stati(F); s[1] = "autorizzata"; s[4] = "non_autorizzata"
        self.assertEqual(D.voci(F, 10.0, s, OGGI, {"ORSINI ALESSANDRO"}), [])
        s[4] = "parziale"
        self.assertTrue(D.voci(F, 10.0, s, OGGI, {"ORSINI ALESSANDRO"})[0]["titolo"].startswith("1 fattura"))

    def test_capo_solo_le_sue_amministrazione_tutte(self):
        F = [fat(1, "2026-12-20", resp="DESSÌ ALESSANDRO"), fat(2, "2026-12-20")]
        self.assertTrue(D.voci(F, 0, stati(F), OGGI, {"ORSINI ALESSANDRO"})[0]["titolo"].startswith("1 fattura"))
        self.assertTrue(D.voci(F, 0, stati(F), OGGI, None)[0]["titolo"].startswith("2 fatture"))

    def test_media_oltre_7_giorni(self):
        v = D.voci([fat(1, "2026-12-27")], 0, stati([fat(1, "x")]), OGGI)
        self.assertEqual((v[0]["urgenza"], v[0]["scadenza"]), ("media", "2026-12-27"))

    def test_da_bloccare_solo_amministrazione(self):
        F = [fat(1, "2027-06-01")]
        self.assertEqual(D.voci(F, 0, stati(F, "da_bloccare"), OGGI, None, amministrazione=True)[0]["id"], "da_bloccare")
        self.assertEqual(D.voci(F, 0, stati(F, "da_bloccare"), OGGI, None, amministrazione=False), [])


if __name__ == "__main__":
    unittest.main()
