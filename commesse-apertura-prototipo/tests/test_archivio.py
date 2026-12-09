import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio as A


class Archivio(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.db = Path(self.d) / "t.db"
        A.DATI = Path(self.d)                                  # i documenti di prova non vanno nei dati veri

    def test_salva_e_legge(self):
        s = A.salva("S2060", dict(cliente="ACME", breve="IMPIANTO", capo="ROSSI MARIO"), "amm", True, self.db)
        self.assertEqual(s["dati"]["cliente"], "ACME")
        self.assertEqual(s["stato"], "bozza")

    def test_capo_cambia_solo_il_team(self):
        A.salva("S2060", dict(cliente="ACME", breve="X", capo="ROSSI MARIO"), "amm", True, self.db)
        s = A.salva("S2060", dict(cliente="CAMBIATO", team=[{"p": "bianchi luca", "a": "R", "eco": True}]), "capo", False, self.db)
        self.assertEqual(s["dati"]["cliente"], "ACME")                       # il capo non tocca gli altri campi
        self.assertEqual(s["dati"]["team"], [dict(p="BIANCHI LUCA", a="R", eco=True)])
        self.assertEqual(s["team_rev"], 1)

    def test_team_senza_doppioni_e_accesso_valido(self):
        s = A.salva("S2060", dict(team=[{"p": "A B", "a": "x"}, {"p": "a b"}, {"p": ""}]), "amm", True, self.db)
        self.assertEqual(s["dati"]["team"], [dict(p="A B", a="RW", eco=False)])

    def test_codice_non_valido(self):
        with self.assertRaises(ValueError):
            A.salva("../etc", {}, "x", True, self.db)

    def test_apertura_richiede_i_dati(self):
        A.salva("S2060", dict(cliente="ACME"), "amm", True, self.db)
        with self.assertRaises(ValueError) as e:
            A.apri("S2060", "", "amm", self.db)
        self.assertIn("descrizione breve", str(e.exception))
        A.salva("S2060", dict(breve="X", capo="ROSSI MARIO"), "amm", True, self.db)
        self.assertEqual(A.apri("S2060", "", "amm", self.db)["stato"], "in_coda")

    def test_variante_senza_descrizione_breve(self):
        A.salva("S2060", dict(cliente="ACME", breve="X", capo="ROSSI MARIO"), "amm", True, self.db)
        A.apri("S2060", "", "amm", self.db)                     # la madre deve essere nel nuovo sistema
        A.salva("S2060Q01", dict(cliente="ACME", capo="ROSSI MARIO"), "amm", True, self.db)
        self.assertEqual(A.apri("S2060Q01", "Q01", "amm", self.db)["stato"], "in_coda")

    def test_esito_e_nuova_revisione(self):
        A.salva("S2060", dict(cliente="ACME", breve="X", capo="R"), "amm", True, self.db)
        A.apri("S2060", "", "amm", self.db)
        A.esito("S2060", "creata", "ok", db=self.db)
        s = A.apri("S2060", "", "amm", self.db)
        self.assertEqual((s["stato"], s["rev"]), ("creata", 1))             # già creata: solo una nuova revisione del verbale
        with self.assertRaises(ValueError):
            A.esito("S9999", "creata", "x", db=self.db)

    def test_gia_aperta(self):
        s = A.segna_gia_aperta("S2050", True, "amm", self.db)
        self.assertEqual(s["stato"], "gia_aperta")
        self.assertEqual(A.richieste(self.db), [])                       # lo script non la vede
        self.assertEqual(A.segna_gia_aperta("S2050", False, "amm", self.db)["stato"], "bozza")
        A.salva("S2051", dict(cliente="A", breve="B", capo="C"), "amm", True, self.db)
        A.apri("S2051", "", "amm", self.db)
        with self.assertRaises(ValueError):
            A.segna_gia_aperta("S2051", True, "amm", self.db)            # già aperta col nuovo sistema

    def test_registro(self):
        A.salva("S2060", dict(cliente="ACME"), "simone", True, self.db)
        self.assertEqual(A.registro("S2060", db=self.db)[0]["chi"], "simone")


    def test_documenti_allegati_e_copia_in_01_amm(self):
        a = A.aggiungi_allegato("S2058", "../../Offerta 123.pdf", 0, b"%PDF-1.4 prova", "Amm", self.db)
        self.assertEqual((a["nome"], a["tipo"], a["dimensione"], a["copiato_il"]), ("Offerta 123.pdf", "", 14, None))
        with self.assertRaises(ValueError):
            A.aggiungi_allegato("S2058", "virus.exe", 0, b"x", "Amm", self.db)
        with self.assertRaises(ValueError):
            A.aggiungi_allegato("S2058", "vuoto.pdf", 0, b"", "Amm", self.db)
        with self.assertRaises(ValueError):
            A.aggiungi_allegato("S20", "x.pdf", 0, b"x", "Amm", self.db)
        with self.assertRaises(ValueError):
            A.aggiungi_allegato("S2058", "x.pdf", 99, b"x", "Amm", self.db)
        A.salva("S2058", dict(doc=[{"tipo": "Offerta"}, {"tipo": "Ordine/1"}]), "t", True, self.db)
        self.assertEqual(A.aggiungi_allegato("S2058", "x.pdf", 1, b"x", "Amm", self.db)["tipo"], "Ordine1")
        self.assertEqual(A.allegati_di("S2058", self.db)[0]["tipo"], "Offerta")     # il tipo è quello della riga del verbale
        info, f = A.allegato(a["id"], self.db)
        self.assertEqual(f.read_bytes(), b"%PDF-1.4 prova")
        # lo script legge le richieste: ogni richiesta porta i suoi documenti
        A.salva("S2058", dict(cliente="ACME", breve="PROVA", capo="ROSSI MARIO"), "t", True, self.db)
        A.apri("S2058", "", "t", self.db)
        r = [x for x in A.richieste(self.db) if x["codice"] == "S2058"][0]
        self.assertEqual(len(r["allegati"]), 2)
        A.allegato_copiato(a["id"], r"K:\\SICIET Commesse\\2058 ACME PROVA\\01_Amm\\Offerta 123.pdf", db=self.db)
        r = [x for x in A.richieste(self.db) if x["codice"] == "S2058"][0]
        self.assertTrue(r["allegati"][0]["copiato_il"])
        with self.assertRaises(ValueError):                   # già in 01_Amm: non si toglie da qui
            A.elimina_allegato(a["id"], "t", self.db)
        A.elimina_allegato(r["allegati"][1]["id"], "t", self.db)
        self.assertEqual(len(A.allegati_di("S2058", self.db)), 1)


if __name__ == "__main__":
    unittest.main()


class TestVarianti(unittest.TestCase):
    def setUp(self):
        self.db = Path(tempfile.mkdtemp()) / "t.db"
        for cod in ("S3000", "S3000Q01"):
            A.salva(cod, dict(cliente="CLI", breve="BREVE", capo="MARIO ROSSI", team=[]), "t", True, db=self.db)

    def test_variante_senza_madre_nel_nuovo_sistema(self):
        with self.assertRaises(ValueError):
            A.apri("S3000Q01", "Q01", "t", db=self.db, riga="S3000Q01 prova")

    def test_variante_con_madre_in_coda_non_cambia_revisione(self):
        A.apri("S3000", "", "t", db=self.db)
        A.apri("S3000Q01", "Q01", "t", db=self.db, riga="S3000Q01 prova")
        m = A.leggi("S3000", self.db)
        self.assertIn("S3000Q01 prova", m["dati"]["varianti"])
        self.assertEqual(m["rev"], 0)

    def test_variante_con_madre_creata_nuova_revisione_una_volta(self):
        A.apri("S3000", "", "t", db=self.db)
        A.esito("S3000", "creata", "ok", db=self.db)
        A.apri("S3000Q01", "Q01", "t", db=self.db, riga="S3000Q01 prova")
        m = A.leggi("S3000", self.db)
        self.assertEqual(m["rev"], 1)
        A.apri("S3000Q01", "Q01", "t", db=self.db, riga="S3000Q01 prova")     # riapertura della variante: la madre non cambia
        self.assertEqual(A.leggi("S3000", self.db)["rev"], 1)
        self.assertEqual(m["dati"]["varianti"].count("S3000Q01"), 1)

    def test_riga_gia_presente_non_fa_revisione(self):
        A.salva("S3000", dict(varianti="S3000Q01 prova"), "t", True, db=self.db)
        A.apri("S3000", "", "t", db=self.db)
        A.esito("S3000", "creata", "ok", db=self.db)
        A.apri("S3000Q01", "Q01", "t", db=self.db, riga="S3000Q01 prova")
        self.assertEqual(A.leggi("S3000", self.db)["rev"], 0)
