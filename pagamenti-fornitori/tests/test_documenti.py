"""Test dei documenti dei subappaltatori e del semaforo (database e cartella temporanei)."""
import sys, tempfile, unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pagamenti import documenti as DOC  # noqa: E402

OGGI = "2026-12-10"


def fattura(fid=1, piva="01234567890", rc=True, data="2026-11-20"):
    return dict(id=fid, fornitore="Impresa Uno", fornitore_piva=piva, reverse_charge=rc, data=data)


class Documenti(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        DOC.DB, DOC.CARTELLA = tmp / "documenti.db", tmp / "documenti"

    def val(self, f, stato="autorizzata"):
        reg = DOC.regimi()
        piva = f["fornitore_piva"]
        return DOC.valuta(f, stato, reg, DOC.documenti_fornitore(piva), DOC.collegamenti().get(f["id"], set()), OGGI)

    def carica(self, f, tipo, **kw):
        base = dict(periodo=None, emesso_il=None, valido_fino=None, nota="", chi="t", post="p")
        base.update(kw)
        return DOC.carica(f, tipo, kw.pop("nome", "doc.pdf") if False else "doc.pdf", kw.pop("contenuto", None) or (b"%PDF" + tipo.encode() + str(base).encode()),
                          base["periodo"], base["emesso_il"], base["valido_fino"], base["nota"], base["chi"], base["post"])

    def test_non_soggetta_senza_reverse_charge(self):
        self.assertIsNone(self.val(fattura(rc=False)))
        self.assertIsNone(self.val(fattura(piva="00926110537")))                       # ICEM esclusa

    def test_eccezione_per_fornitore(self):
        DOC.imposta_regime("01234567890", False, [], "solo materiale", "t", "p")
        self.assertIsNone(self.val(fattura()))
        DOC.imposta_regime("01234567890", True, [], "", "t", "p")
        self.assertIsNotNone(self.val(fattura(rc=False)))

    def test_arancione_senza_documenti_e_rosso_se_scaduti(self):
        v = self.val(fattura())
        self.assertEqual(v["semaforo"], "arancione")
        self.assertEqual({t["stato"] for t in v["tipi"]}, {"manca"})
        f = fattura()
        self.carica(f, "durc", emesso_il="2026-01-05")                                   # +120 gg: scaduto
        self.assertEqual(self.val(f)["semaforo"], "rosso")

    def test_verde_con_tutto_e_capo(self):
        f = fattura()
        self.carica(f, "durc", emesso_il="2026-11-01")
        self.carica(f, "durf", emesso_il="2026-10-15")
        self.carica(f, "visura", emesso_il="2026-10-01")                                  # dal 14/12 la visura è richiesta
        self.carica(f, "retributiva", periodo="2026-11")
        self.carica(f, "contributiva", periodo="2026-11")
        self.assertEqual(self.val(f)["semaforo"], "verde")
        self.assertEqual(self.val(f, "da_valutare")["semaforo"], "arancione")           # manca la conferma del capo
        self.assertEqual(self.val(f, "da_bloccare")["semaforo"], "rosso")

    def test_documenti_a_scadenza_valgono_per_piu_fatture_i_mensili_no(self):
        f1, f2 = fattura(1), fattura(2, data="2026-11-28")
        self.carica(f1, "durc", emesso_il="2026-11-01")
        self.carica(f1, "durf", emesso_il="2026-10-15")
        self.carica(f1, "visura", emesso_il="2026-10-01")
        self.carica(f1, "retributiva", periodo="2026-11")
        self.carica(f1, "contributiva", periodo="2026-11")
        self.assertEqual(self.val(f1)["semaforo"], "verde")
        v2 = {t["id"]: t["stato"] for t in self.val(f2)["tipi"]}
        self.assertEqual((v2["durc"], v2["durf"], v2["retributiva"], v2["contributiva"]), ("ok", "ok", "manca", "manca"))
        d = next(t for t in self.val(f2)["tipi"] if t["id"] == "retributiva")
        self.assertEqual(len(d["disponibili"]), 1)                                       # lo stesso mese: si può collegare
        DOC.collega(f2, d["disponibili"][0], True, "t", "p")
        self.assertEqual({t["id"]: t["stato"] for t in self.val(f2)["tipi"]}["retributiva"], "ok")

    def test_non_valido_diventa_rosso_e_serve_motivo(self):
        f = fattura()
        did = self.carica(f, "retributiva", periodo="2026-11")
        with self.assertRaises(ValueError):
            DOC.imposta_stato(did, "non_valido", "", "t", "p")
        DOC.imposta_stato(did, "non_valido", "LUL di un altro mese", "t", "p")
        st = {t["id"]: t["stato"] for t in self.val(f)["tipi"]}
        self.assertEqual(st["retributiva"], "non_valido")
        self.assertEqual(self.val(f)["semaforo"], "rosso")
        DOC.imposta_stato(did, "eliminato", "caricato per errore", "t", "p")
        self.assertEqual({t["id"]: t["stato"] for t in self.val(f)["tipi"]}["retributiva"], "manca")

    def test_polizza_solo_se_richiesta(self):
        f = fattura()
        self.assertNotIn("polizza", [t["id"] for t in self.val(f)["tipi"]])
        DOC.imposta_regime(f["fornitore_piva"], None, ["polizza"], "", "t", "p")
        self.assertIn("polizza", [t["id"] for t in self.val(f)["tipi"]])

    def test_scadenze_calcolate(self):
        self.assertEqual(DOC.scadenza_calcolata("durc", "2026-11-01"), "2027-03-01")
        self.assertEqual(DOC.scadenza_calcolata("durf", "2026-10-31"), "2027-02-28")
        self.assertEqual(DOC.scadenza_calcolata("visura", "2026-08-31"), "2027-02-28")
        self.assertIsNone(DOC.scadenza_calcolata("polizza", "2026-01-01"))

    def test_file_controlli_e_download(self):
        f = fattura()
        with self.assertRaises(ValueError):
            DOC.carica(f, "durc", "virus.exe", b"x", None, "2026-11-01", None, "", "t", "p")
        with self.assertRaises(ValueError):
            DOC.carica(f, "polizza", "p.pdf", b"x", None, None, None, "", "t", "p")      # senza scadenza
        with self.assertRaises(ValueError):
            DOC.carica(f, "retributiva", "l.pdf", b"x", None, None, None, "", "t", "p")  # senza mese
        did = DOC.carica(f, "durc", "durc.pdf", b"%PDF-1", None, "2026-11-01", None, "", "t", "p")
        self.assertEqual(DOC.contenuto(did)["contenuto"], b"%PDF-1")
        with self.assertRaises(ValueError):
            DOC.carica(f, "durc", "copia.pdf", b"%PDF-1", None, "2026-11-01", None, "", "t", "p")   # stesso file
        self.assertTrue(DOC.registro(piva=f["fornitore_piva"]))


if __name__ == "__main__":
    unittest.main()


class Avvisi(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        DOC.DB, DOC.CARTELLA = tmp / "documenti.db", tmp / "documenti"

    def test_avviso_una_volta_per_documento_e_tipo(self):
        f = fattura()
        f["da_pagare"] = 1000.0
        DOC.carica(f, "durc", "d.pdf", b"%PDF-1", None, "2026-08-20", None, "", "t", "p")      # scade 2026-12-18
        DOC.carica(f, "durf", "f.pdf", b"%PDF-2", None, "2026-11-20", None, "", "t", "p")      # scade 2027-03-20: lontano
        r = DOC.avvisi_scadenza([f], "2026-12-10")
        self.assertEqual([(x[1], x[3]) for x in r], [("DURC e comunicazione INAIL", 8)])
        self.assertEqual(DOC.avvisi_scadenza([f], "2026-12-11"), [])                           # già segnalato
        r2 = DOC.avvisi_scadenza([f], "2026-12-20")                                            # ora è scaduto: nuovo avviso
        self.assertEqual([(x[1], x[3]) for x in r2], [("DURC e comunicazione INAIL", -2)])

    def test_un_documento_nuovo_spegne_l_avviso(self):
        f = fattura()
        f["da_pagare"] = 1.0
        DOC.carica(f, "durc", "d.pdf", b"%PDF-1", None, "2026-08-20", None, "", "t", "p")
        DOC.carica(f, "durc", "n.pdf", b"%PDF-9", None, "2026-12-05", None, "", "t", "p")      # rinnovato
        self.assertEqual(DOC.avvisi_scadenza([f], "2026-12-10"), [])

    def test_non_soggetti_non_avvisano(self):
        f = fattura(rc=False)
        f["da_pagare"] = 1.0
        DOC.carica(fattura(), "durc", "d.pdf", b"%PDF-1", None, "2026-08-20", None, "", "t", "p")
        self.assertEqual(DOC.avvisi_scadenza([f], "2026-12-10"), [])


class TestStorico(unittest.TestCase):
    def test_buchi_e_ruoli(self):
        import tempfile
        from pagamenti import documenti as D
        with tempfile.TemporaryDirectory() as t:
            D.DB = Path(t) / "d.db"; D.CARTELLA = Path(t) / "doc"
            f = dict(id=0, fornitore_piva="123", fornitore="X")
            D.carica(f, "durc", "a.pdf", b"1", None, "2026-01-10", "2026-05-10", "", "t", "p", collega=False)
            D.carica(f, "durc", "b.pdf", b"2", None, "2026-06-20", "2026-10-18", "", "t", "p", collega=False)
            s = D.storico_fornitore("123", oggi="2026-07-01")
            durc = next(x for x in s["tipi"] if x["id"] == "durc")
            self.assertEqual(durc["stato"], "ok")
            self.assertEqual(durc["buchi"], [dict(da="2026-05-11", a="2026-06-19")])
            self.assertEqual([d["ruolo"] for d in durc["documenti"]], ["attuale", "scaduto"])
            e = D.scheda_fornitori([dict(id=1, fornitore_piva="123", fornitore="X", reverse_charge=True, da_pagare=10, scadenza="2026-08-01")], oggi="2026-07-01")
            self.assertEqual(e[0]["tipi"]["durc"]["stato"], "ok")
            self.assertEqual(e[0]["tipi"]["durf"]["stato"], "manca")


class TestContratti(unittest.TestCase):
    def test_nomi(self):
        from pagamenti.contratti import stesso_fornitore as s
        self.assertTrue(s("MONTESI", "MONTESI IMPIANTI SAS"))
        self.assertTrue(s("ANTONIO MONACHINO", "MONACHINO ANTONIO"))
        self.assertTrue(s("COOPNEXT SOC. COOPERATIVA", "COOPNEXT Società Cooperativa"))
        self.assertFalse(s("ALBANESI SRL", "ALBANESI ALVARO"))
        self.assertFalse(s("RF COSTRUZIONI SRL", "RF IMPIANTI SRL"))
        self.assertTrue(s("S-IMPIANTI", "S-IMPIANTI di Scrima Salvatore"))
        self.assertTrue(s("ITM SRL", "IDRO TERMICA MASTROIANNI - ITM S.R.L."))

    def test_contratto_fattura(self):
        from pagamenti.contratti import contratto_fattura as cf
        c = [dict(id="01/25", commessa="S1845", ordine="25/00591", stato="firmato"), dict(id="02/25", commessa="S1878", ordine="", stato="firmato")]
        self.assertEqual(cf(dict(ordini=[dict(numero="25/00591")], commesse=[]), c)["tipo"], "indicato")
        self.assertEqual(cf(dict(ordini=[], commesse=[dict(commessa="S1878V01", varianti=["S1878V01"])]), c)["contratti"][0]["id"], "02/25")
        self.assertEqual(cf(dict(ordini=[], commesse=[dict(commessa="S9", varianti=[])]), c)["tipo"], "nessuno")

    def test_abbina_ordini(self):
        from pagamenti.contratti import abbina_ordini
        ordini = [dict(numero="25/00591", commessa="S1845", fatturato=10.0, fatture=1, primo="2025-01-01", ultimo="2025-02-01"),
                  dict(numero="25/00591", commessa="", fatturato=0.0, fatture=1, primo="2025-01-01", ultimo="2025-02-01"),
                  dict(numero="26/00100", commessa="S1825V02", fatturato=5.0, fatture=1, primo="2026-01-01", ultimo="2026-02-01"),
                  dict(numero="26/00200", commessa="S9999", fatturato=5.0, fatture=1, primo="2026-01-01", ultimo="2026-03-01")]
        contratti = [dict(id="01/25", commessa="S1845", ordine="25/00591", stato="firmato"), dict(id="02/25", commessa="S1825", ordine="", stato="firmato"),
                     dict(id="03/25", commessa="S1000", ordine="25/09999", stato="firmato")]
        out, senza = abbina_ordini(ordini, contratti)
        per = {o["numero"]: o["contratto"] for o in out}
        self.assertEqual(len(out), 3)
        self.assertEqual(per["25/00591"], dict(tipo="indicato", contratti=["01/25"]))
        self.assertEqual(per["26/00100"], dict(tipo="probabile", contratti=["02/25"]))
        self.assertEqual(per["26/00200"]["tipo"], "nessuno")
        self.assertEqual(senza, ["03/25"])
