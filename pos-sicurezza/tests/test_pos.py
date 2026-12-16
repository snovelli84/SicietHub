import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pos import commesse, db, modello, nomi, persone  # noqa: E402


class Pos(unittest.TestCase):
    def test_nomi_in_ordine_diverso(self):
        self.assertTrue(nomi.stessa("LAPO BONI UVA", "BONI UVA LAPO"))
        self.assertTrue(nomi.stessa("Dessì Alessandro", "DESSI' ALESSANDRO"))
        self.assertFalse(nomi.stessa("Rossi Mario", "Rossi Luca"))

    def test_salvataggio_con_revisioni(self):
        prima = db.DB
        with tempfile.TemporaryDirectory() as d:
            db.DB = Path(d) / "t.db"
            try:
                self.assertEqual(db.salva("S1000", {"a": 1}, 0, "valeria"), 1)
                self.assertEqual(db.salva("S1000", {"a": 2}, 1, "valeria"), 2)
                with self.assertRaises(ValueError):               # un altro ha salvato nel frattempo
                    db.salva("S1000", {"a": 3}, 1, "simone")
                self.assertEqual(db.leggi("S1000")["dati"], {"a": 2})
                self.assertEqual(db.leggi("S1000")["rev"], 2)
            finally:
                db.DB = prima

    def test_allegato_solo_della_propria_commessa(self):
        e = [x for x in commesse.elenco() if x["allegati"]]
        if not e:
            self.skipTest("nessun allegato in archivio")
        s = commesse.scheda(e[0]["codice"])
        self.assertIsNotNone(commesse.file_allegato(e[0]["codice"], s["allegati"][0]["id"]))
        self.assertIsNone(commesse.file_allegato("S0001", s["allegati"][0]["id"]))
        self.assertIsNone(commesse.file_allegato(e[0]["codice"], 999999))

    def test_controlli(self):
        oggi = date(2026, 12, 16)
        dati = dict(cantiere=dict(modo="appaltatrice", committente=dict(nome="BH NP", indirizzo="Via X", cf="1"), appaltatrice=dict(nome="Ing. Ferrari", indirizzo="Modena", cf="2"),
                                  capocantiere="Rossi Mario", tel_capocantiere="1", ubicazione="Firenze", data_inizio="2026-12-14"),
                    schede=[], lavoratori=[dict(nome="Rossi Mario")], mezzi=[], attrezzature=[], capitolo4=dict(testo="x"))
        lav = [dict(nome="Rossi Mario", trovato=True, dati=dict(nome="ROSSI MARIO", visita="2025-01-10", visita_prossima="2026-01-10", visita_stato="scaduto",
                                                              abilitazioni_scadute=["PLE"], ruoli_proposti=dict(preposto=False, antincendio=True, primo_soccorso=True)))]
        testi = [(c["gravita"], c["testo"]) for c in modello.controlli(dati, lav, oggi)]
        self.assertIn(("bloccante", "Nessuna scheda di fase con attività e rischi: mancano le tabelle dei rischi."), testi)
        self.assertIn(("bloccante", "ROSSI MARIO: visita medica scaduta il 2026-01-10."), testi)
        self.assertIn(("bloccante", "Nessun preposto tra i lavoratori."), testi)
        self.assertTrue(any("abilitazioni scadute (PLE)" in t for g, t in testi))
        lav[0]["ruoli"] = dict(preposto=True)                      # deciso a mano: vale più della proposta
        self.assertNotIn(("bloccante", "Nessun preposto tra i lavoratori."), [(c["gravita"], c["testo"]) for c in modello.controlli(dati, lav, oggi)])
        dati["cantiere"]["capocantiere"] = ""
        self.assertIn(("bloccante", "Manca il capocantiere (da scegliere tra i lavoratori)."), [(c["gravita"], c["testo"]) for c in modello.controlli(dati, lav, oggi)])

    def test_migrazione_bozza_v01(self):
        vecchia = dict(cantiere=dict(committente="ING.FERRARI", capocantiere="LAPO BONI UVA", impresa_affidataria="S.I.C.I.E.T. SRL"),
                       schede_fasi=["esecuzione-degli-interventi-di-installazione"], lavoratori=[dict(nome="LAPO BONI UVA")], lavorazioni=[dict(n="1", descrizione="x", note="")])
        prima, modello.clienti.unico = modello.clienti.unico, lambda nome: None        # il test non deve dipendere da Mago
        try:
            n = modello.migra(vecchia)
        finally:
            modello.clienti.unico = prima
        self.assertEqual((n["cantiere"]["modo"], n["cantiere"]["appaltatrice"]["nome"], n["cantiere"]["committente"]["nome"]), ("appaltatrice", "ING.FERRARI", ""))
        self.assertEqual((n["cantiere"]["responsabile_commessa"], n["cantiere"]["capocantiere"]), ("LAPO BONI UVA", ""))
        self.assertEqual(len(n["schede"]), 1)
        self.assertIn("disattivazione-alimentazione", n["schede"][0]["blocchi"])
        self.assertNotIn("schede_fasi", n)
        self.assertEqual(modello.migra(n)["cantiere"]["modo"], "appaltatrice")        # ripetibile

    def test_sigle_solo_abilitazioni_valide(self):
        oggi = date(2026, 12, 16)
        comp = [("ABILITAZIONE PER LAVORI IN QUOTA E DPI 3 CAT", None, date(2031, 1, 1)), ("ABILITAZIONE USO DPI VIE RESPIRATORE - APVR", None, date(2027, 3, 3)),
                ("QUALIFICA PREPOSTO", None, date(2028, 2, 20)), ("ABILITAZIONE PLE", None, date(2023, 1, 8))]
        self.assertEqual(persone.sigle(comp, oggi), ["DPI3(vr+ia)", "PR"])


class Word(unittest.TestCase):
    def test_nomi_e_date(self):
        from pos import word
        self.assertEqual(word.titolo_nome("BONI UVA LAPO"), "Boni Uva Lapo")
        self.assertEqual(word.titolo_nome("D'ORSI ALESSANDRO"), "D'Orsi Alessandro")
        self.assertEqual((word.data_it("2026-11-16"), word.data_it("2026-11-16", True), word.data_it("")), ("16/11/2026", "16/11/26", ""))
        self.assertEqual(word.titolo_pos(dict(cantiere=dict(documento="POS_S-2060 ING.FERRARI REALIZZAZIONE IMPIANTO ELETTRICO_ Rev 00"))), "POS S-2060 ING.FERRARI REALIZZAZIONE IMPIANTO ELETTRICO")

    def test_sostituzione_su_testo_spezzato_in_piu_run(self):
        from pos import word
        par = '<w:p><w:r><w:t>Albinia, 15</w:t></w:r><w:r><w:t>/</w:t></w:r><w:r><w:t xml:space="preserve">12</w:t></w:r><w:r><w:t>/2026</w:t></w:r><w:r><w:tab/><w:t>Firma</w:t></w:r></w:p>'
        nuovo, ok = word.sostituisci_in_paragrafo(par, "15/12/2026", "20/01/2027")
        self.assertTrue(ok)
        self.assertEqual("".join(__import__("re").findall(r"<w:t[^>]*>([^<]*)</w:t>", nuovo)), "Albinia, 20/01/2027Firma")
        self.assertIn("<w:tab/>", nuovo)                                     # la tabulazione resta

    def test_tabella_si_allarga_e_si_restringe(self):
        from pos import word
        cella = lambda t: f'<w:tc><w:tcPr><w:tcW w:w="100" w:type="dxa"/></w:tcPr><w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/></w:rPr><w:t>{t}</w:t></w:r></w:p></w:tc>'
        riga = lambda *t: '<w:tr w14:paraId="AAAA" w:rsidR="1">' + "".join(cella(x) for x in t) + "</w:tr>"
        tbl = "<w:tbl>" + riga("N", "Nome") + riga("1", "x") + riga("2", "y") + riga("3", "z") + "</w:tbl>"
        out = word.riempi_tabella(tbl, [["1", "A"], ["2", "B"], ["3", "C"], ["4", "D"], ["5", "E"]])
        self.assertEqual(out.count("<w:tr "), 6)                              # intestazione + 5
        self.assertNotIn("w14:paraId", out.split("</w:tr>", 1)[1])            # nessun identificatore duplicato nelle righe nuove
        self.assertEqual(word.riempi_tabella(tbl, [], 2).count("<w:tr "), 3)  # tabella vuota: due righe bianche numerate
        self.assertIn("<w:b/>", out)                                          # il carattere del modello si mantiene


if __name__ == "__main__":
    unittest.main()
