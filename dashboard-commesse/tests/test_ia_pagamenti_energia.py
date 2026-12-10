"""Prove degli strumenti ARIA «SICIET Pagamenti Fornitori» e «SICIET Energia» con dati finti (nessuna rete, nessun file reale)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "servizio/aria"))
import energia_tool  # noqa: E402
import pagamenti_tool  # noqa: E402


class TestPagamenti(unittest.TestCase):
    def setUp(self):
        self.visti = []
        fatt = [dict(id=1, fornitore="ROSSI SRL", fornitore_piva="1", numero="1/A", data="2026-11-01", da_pagare=100.0, scadenza="2026-11-30", giorni_alla_scadenza=-10, scaduta=True,
                     stato="da_valutare", commesse=[dict(commessa="S1", responsabile="BIANCHI MARIO")], bloccata_mago=False),
                dict(id=2, fornitore="VERDI SPA", fornitore_piva="2", numero="2/A", data="2026-12-01", da_pagare=50.0, scadenza="2026-12-20", giorni_alla_scadenza=10, scaduta=False,
                     stato="autorizzata", commesse=[dict(commessa="S2", responsabile="NERI ANNA")], bloccata_mago=False)]
        self.t = pagamenti_tool.Tools()
        self.t.valves.file_permessi = ""

        def dati(percorso, utente):
            self.visti.append(percorso)
            if percorso == "/api/fatture":
                return dict(fatture=fatt, estratto_il="2026-12-10T12:00:00", documenti_abilitato=False)
            raise PermissionError("Questa informazione è riservata ad Amministrazione e Direzione.")
        self.t._dati = dati

    def test_riepilogo(self):
        r = self.t.riepilogo_pagamenti()
        self.assertIn("Fatture da pagare: 2 per 150,00 €", r)
        self.assertIn("Scadute: 1 per 100,00 €", r)

    def test_filtri(self):
        r = self.t.fatture_fornitori(scadenza="scadute")
        self.assertIn("ROSSI SRL", r)
        self.assertNotIn("VERDI", r)
        self.assertIn("1 fatture per 100,00 €", r)
        self.assertIn("VERDI", self.t.fatture_fornitori(fornitore="verdi", scadenza="15"))

    def test_riservato(self):
        self.assertIn("riservata", self.t.subappalti_da_controllare())

    def test_intestazioni_capo_e_direzione(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "u.json"
            f.write_text(json.dumps({"capo@x.it": {"capo": "Mario Bianchi", "nome": "Mario Bianchi", "gruppi": ["R_CapiCommessa"], "servizi": ["pagamenti", "aria"]},
                                     "dir@x.it": {"tutto": True, "nome": "Simone Novelli", "gruppi": ["R_Direzione"], "servizi": ["pagamenti", "energia"]},
                                     "no@x.it": {"capo": "Zeta", "servizi": ["aria"]}}))
            t = pagamenti_tool.Tools()
            t.valves.file_permessi = str(f)
            h = t._intestazioni({"email": "CAPO@x.it"})
            self.assertEqual(h["X-Hub-Solo-Mie"], "1")
            self.assertIn("R_CapiCommessa", h["X-Hub-Gruppi"])
            h = t._intestazioni({"email": "dir@x.it"})
            self.assertNotIn("X-Hub-Solo-Mie", h)
            with self.assertRaises(PermissionError):
                t._intestazioni({"email": "no@x.it"})
            with self.assertRaises(PermissionError):
                t._intestazioni({"email": "sconosciuto@x.it"})


class TestEnergia(unittest.TestCase):
    def setUp(self):
        m = lambda a, me, q, c, vet="elettrico": dict(tipo="mensile", dati=dict(anno=a, mese=me, sito="S1", vettore=vet, quantita=q, um="kWh", costo=c))
        self.t = energia_tool.Tools()
        self.t.valves.file_permessi = ""
        self.t._voci = [m(2025, 1, 100, 20), m(2025, 2, 100, 20), m(2026, 1, 150, 45), m(2026, 3, 10, 1),
                        dict(tipo="carbtx", dati=dict(tx=[dict(t="AB123CD", d="2026-11-10", l=50.0, v=100.0, c="gasolio"), dict(t="AB123CD", d="2026-11-20", l=30.0, v=60.0, c="gasolio")]))]

    def test_consumi(self):
        r = self.t.consumi_e_costi(vettore="elettrico", anno="2025")
        self.assertIn("200 kWh", r)
        self.assertIn("40,00 €", r)

    def test_confronto_stessi_mesi(self):
        r = self.t.confronto_anni("elettrico", "2025", "2026")
        self.assertIn("1 mesi", r)                      # solo gennaio è in entrambi
        self.assertIn("+50,0 %", r)
        self.assertIn("+125,0 %", r)

    def test_carburante(self):
        r = self.t.carburante_per_mezzo(targa="ab123")
        self.assertIn("80,0 litri", r)
        self.assertIn("160,00 €", r)

    def test_solo_direzione(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "u.json"
            f.write_text(json.dumps({"a@x.it": {"tutto": True, "servizi": ["pagamenti"]}, "b@x.it": {"tutto": True, "servizi": ["energia"]}}))
            t = energia_tool.Tools()
            t.valves.file_permessi = str(f)
            t._voci = self.t._voci
            self.assertIn("riservati alla Direzione", t.consumi_e_costi(__user__={"email": "a@x.it"}))
            self.assertIn("kWh", t.consumi_e_costi(__user__={"email": "b@x.it"}))


if __name__ == "__main__":
    unittest.main()
