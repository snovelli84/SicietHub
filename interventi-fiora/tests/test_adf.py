import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import adf_sync as S  # noqa: E402
import archivio as A  # noqa: E402

JPG = b"\xff\xd8\xff" + b"x" * 200


class Finto:
    """Il servizio su Cloudflare, ma in memoria."""
    def __init__(self, rapporti, foto_ok=True):
        self.rapporti, self.foto_ok, self.chiamate, self.ok = rapporti, foto_ok, [], []

    def chiama(self, metodo, percorso, corpo=None, grezzo=False):
        self.chiamate.append((metodo, percorso, corpo))
        if percorso == "/mac/rapporti":
            return {"rapporti": self.rapporti}
        if percorso.startswith("/mac/foto/"):
            if not self.foto_ok:
                raise RuntimeError("giù")
            return JPG
        if percorso == "/mac/ok":
            self.ok += corpo["uids"]
        return {}


class TestAdf(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.d.name, "t.db")
        self._dati = A.DATI
        A.DATI = Path(self.d.name)
        self.o = A.crea(dict(odl="911000001", oda="4200000001", comune="Scansano", impianto="Nodo", intervento="Prova", commessa="S1856"), "t", self.db)
        self.chiave = S.chiave_odl(self.o)

    def tearDown(self):
        A.DATI = self._dati
        self.d.cleanup()

    def rapporto(self, uid="uid00001", foto=()):
        return dict(uid=uid, login="mario.rossi", nome="Mario Rossi", ricevuto=1, foto=list(foto),
                    rapporto=dict(odl_chiave=self.chiave, data="2026-12-09", stato="Completato", ore=6, attivita="Fatto", materiali="2 connettori", note=""))

    def test_utenti_password_e_revoca(self):
        u, pw = A.crea_utente_adf("Mario.Rossi", "Mario Rossi", ["S1856"], "t", self.db)
        self.assertEqual(u["login"], "mario.rossi")
        c = A.utenti_per_cloud(self.db)[0]
        self.assertEqual(c["hash"], A.impronta_adf(pw, c["sale"]))
        self.assertNotIn(pw, str(c))
        with self.assertRaises(ValueError):
            A.crea_utente_adf("mario.rossi", "x", [], "t", self.db)
        with self.assertRaises(ValueError):
            A.crea_utente_adf("luigi", "Luigi", ["S9999"], "t", self.db)
        v = A.utenti_per_cloud(self.db)[0]["versione"]
        pw2 = A.modifica_utente_adf("mario.rossi", "t", nuova_password=True, db=self.db)
        n = A.utenti_per_cloud(self.db)[0]
        self.assertNotEqual(pw, pw2)
        self.assertEqual(n["hash"], A.impronta_adf(pw2, n["sale"]))
        self.assertEqual(n["versione"], v + 1)                      # i telefoni già entrati perdono l'accesso
        A.modifica_utente_adf("mario.rossi", "t", attivo=False, db=self.db)
        self.assertFalse(A.utenti_per_cloud(self.db)[0]["attivo"])

    def test_elenco_odl_senza_importi(self):
        o = [x for x in S.odl_aperti(self.db) if x["odl"] == "911000001"][0]
        self.assertEqual(o["chiave"], self.chiave)
        self.assertFalse({"importo", "importo_sal", "n_consuntivo"} & set(o))

    def test_importa_rapporto_con_foto(self):
        sv = Finto([self.rapporto(foto=[dict(fid="foto0001", nome="a.jpg", tipo="image/jpeg")])])
        st = S.sincronizza(sv, self.db)
        self.assertTrue(st["ok"], st)
        self.assertEqual(sv.ok, ["uid00001"])
        r = A.rapporti_di(self.o["id"], self.db)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["creato_da"], "Mario Rossi")
        self.assertEqual(len(r[0]["foto"]), 1)
        d = A.leggi(self.o["id"], self.db)
        self.assertEqual(d["stato"], "Completato")                 # lo stato dell'ODL segue il rapporto
        self.assertEqual(d["data_termine"], "2026-12-09")

    def test_foto_che_non_arriva_non_duplica_il_rapporto(self):
        rap = [self.rapporto(foto=[dict(fid="foto0002", nome="b.jpg", tipo="image/jpeg")])]
        sv = Finto(rap, foto_ok=False)
        S.sincronizza(sv, self.db)
        self.assertEqual(sv.ok, [])                                 # non si cancella dal servizio: ritenta
        sv2 = Finto(rap)
        S.sincronizza(sv2, self.db)
        self.assertEqual(sv2.ok, ["uid00001"])
        r = A.rapporti_di(self.o["id"], self.db)
        self.assertEqual((len(r), len(r[0]["foto"])), (1, 1))

    def test_odl_sparito_non_blocca_gli_altri(self):
        cattivo = self.rapporto("uid00002")
        cattivo["rapporto"]["odl_chiave"] = "S1856:999999:0"
        sv = Finto([cattivo, self.rapporto("uid00003")])
        st = S.sincronizza(sv, self.db)
        self.assertEqual(sv.ok, ["uid00003"])
        self.assertFalse(st["ok"])


if __name__ == "__main__":
    unittest.main()
