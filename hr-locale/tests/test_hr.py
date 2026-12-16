import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio as A      # noqa: E402
import cartellini as C    # noqa: E402
import riepilogo as R  # noqa: E402
import timbrature as T  # noqa: E402
import incrocio as I      # noqa: E402

TESTO = """PAGINE: 1
--- pagina 1
Cartellino
Sede : X Dipendente : Rossi
Badge : 00000000000000000012
Mario Codice Dip. : Cod. Fisc. :
Do 01/11/2026 Festa
Lu 02/11/2026 08:00 12:00
13:00 17:00
08:00 08:00 Ma 03/11/2026 08:00
Me 04/11/2026
Sa 07/11/2026 08:00 11:30
03:30
Totale Ore Straordinarie :
11:30
Data di Stampa : 03/12/2026 11:45 1
"""


class HR(unittest.TestCase):
    def test_lettura(self):
        c = C.leggi(TESTO)
        p = c["persone"][0]
        self.assertEqual((c["mese"], p["badge"], p["cognome"], p["nome"]), ("2026-11", "12", "Rossi", "Mario"))
        self.assertEqual(p["giorni"]["2026-11-02"]["timbrature"], ["08:00", "12:00", "13:00", "17:00"])
        self.assertEqual((p["giorni"]["2026-11-02"]["minuti"], p["totale_stampato"]), (480, 690))
        self.assertEqual(p["giorni"]["2026-11-07"]["timbrature"], ["08:00", "11:30"])

    def test_controllo(self):
        c = C.leggi(TESTO)
        ore = {("7", "2026-11-02"): 8}
        fai = lambda cart, cfg, causali={}, **k: I.prospetto("2026-11", c["persone"], cart, {"12": cfg}, ore, causali, oggi="2026-11-05", **k)[0]
        r = fai(c, dict(codici=["7"]))
        self.assertEqual(r["conta"], {"ok": 1, "rapportino": 2, "timbratura": 2})
        # durante il mese, senza cartellino: solo i rapportini
        self.assertEqual(fai(None, dict(codici=["7"]))["conta"], {"ok": 1, "rapportino": 2})
        r = fai(c, dict(codici=[], amministrativo=True), {"12|2026-11-04": dict(causale="Ferie")})
        self.assertEqual(r["conta"], {"ok": 1, "timbratura": 1, "giustificato": 1})
        self.assertIn("2026-04-06", I.festivita(2026))

    def test_quali_timbrature_mancano(self):
        a = lambda *t, **k: T.analizza(list(t), **k)
        self.assertEqual(a("12:02", "13:28", "17:33"), (True, "manca l'entrata del mattino"))
        self.assertEqual(a("07:55", "13:28", "17:33"), (True, "manca l'uscita per la pausa"))
        self.assertEqual(a("07:55", "12:31", "17:33"), (True, "manca il rientro dalla pausa"))
        self.assertEqual(a("07:55", "12:31", "13:29"), (True, "manca l'uscita della sera"))
        self.assertEqual(a("12:30", "13:30"), (True, "manca l'entrata del mattino e l'uscita della sera"))
        self.assertEqual(a("07:58", "17:20"), (True, "pausa non timbrata"))
        self.assertEqual(a("07:58", "12:30"), (False, ""))                      # mezza giornata
        self.assertEqual(a("13:30", "17:15"), (False, ""))
        self.assertEqual(a("07:58"), (True, "c'è solo l'entrata del mattino"))
        self.assertEqual(a("07:58", "07:59", "12:30", "13:30", "17:15"), (False, "timbratura ripetuta alle 07:59"))

    def test_ore_dalle_timbrature(self):
        self.assertEqual(T.ore(["12:02", "13:28", "17:33"]), (245, 487))        # il pomeriggio è certo
        self.assertEqual(T.ore(["08:00", "12:00", "13:30", "17:30"]), (480, None))
        self.assertEqual(T.ore(["08:00", "17:30"]), (0, 480))
        self.assertEqual(T.ore(["08:00", "12:00"]), (240, None))
        self.assertEqual(T.ore(["08:00"]), (0, None))
        self.assertEqual(T.ipotesi(["06:53", "18:12"]), "se pausa 12:00–13:30")
        self.assertEqual(T.ipotesi(["12:02", "13:28", "17:33"]), "se entrata alle 8:00")

    def test_solo_chi_ha_lavorato(self):
        c = C.leggi(TESTO)
        self.assertEqual(len(I.attivi(c, {}, {})), 1)                           # ha timbrature
        for g in c["persone"][0]["giorni"].values():
            g["timbrature"] = []
        self.assertEqual(I.attivi(c, {"12": dict(codici=["7"])}, {}), [])
        self.assertEqual(len(I.attivi(c, {"12": dict(codici=["7"])}, {("7", "2026-11-02"): 8})), 1)

    def test_riepilogo_excel(self):
        self.assertEqual([R.valore("6/P"), R.valore("F"), R.valore("2,5/F"), R.valore(8.0), R.valore("0/m")],
                         [(6.0, "P"), (0.0, "F"), (2.5, "F"), (8.0, ""), (0.0, "M")])
        riga = lambda ore, sigla="": dict(ore=ore, sigla=sigla, commesse=[])
        excel = dict(persone={"ROSSI MARIO": dict(gruppo="A", giorni={"2026-11-04": riga(0, "F"), "2026-11-02": riga(7)}),
                              "BIANCHI ANNA": dict(gruppo="B", giorni={"2026-11-02": riga(8)})})
        c = C.leggi(TESTO)
        out = I.prospetto("2026-11", c["persone"], c, {"12": dict(codici=["7"])}, {("7", "2026-11-02"): 8}, {}, excel, oggi="2026-11-05")
        self.assertEqual(len(out), 1)                       # chi è solo nell'Excel non entra
        self.assertEqual((out[0]["conta"]["giustificato"], out[0]["conta"]["diff"]), (1, 1))

    def test_abbinamento(self):
        mago = {"7": "ROSSI MARIO", "8": "Mario Rossi", "9": "ROSSI MARIA"}
        self.assertEqual(I.abbina(dict(cognome="Rossi", nome="Mario"), mago), ["7", "8"])

    def test_causali(self):
        with tempfile.TemporaryDirectory() as d:
            A.DATI = Path(d)
            A.salva_causale("12", "2026-11-04", "Ferie", "x", "Prova", "")
            self.assertEqual(A.causali()["12|2026-11-04"]["causale"], "Ferie")
            A.salva_causale("12", "2026-11-04", "", "", "Prova", "")
            self.assertEqual(A.causali(), {})
            with self.assertRaises(ValueError):
                A.salva_causale("12", "2026-11-04", "Inventata", "", "Prova", "")


class SenzaCartellino(unittest.TestCase):
    def test_solo_rapportini(self):
        cart = [dict(badge="1", cognome="Rossi", nome="Mario")]
        nomi = {"S1": "ROSSI MARIO", "S2": "BIANCHI LUCA", "I2": "BIANCHI LUCA", "S3": "VERDI ANNA"}
        ore = {("S1", "2026-11-02"): 8, ("S2", "2026-11-02"): 8, ("S3", "2026-10-02"): 8}
        s = I.senza_cartellino(cart, {"1": {"codici": ["S1"]}}, nomi, ore, {"2026-11"})
        self.assertEqual([(p["badge"], p["cognome"], p["codici"]) for p in s], [("M-I2", "Bianchi Luca", ["I2", "S2"])])
        r = I.prospetto("2026-11", s, dict(persone=[], stampato_il=""), {"M-I2": {"codici": ["I2", "S2"]}}, ore, {}, oggi="2026-11-04")[0]
        self.assertTrue(r["senza_cartellino"])
        self.assertEqual((r["conta"].get("rapportino"), r["conta"].get("timbratura")), (1, None))


class DueSedi(unittest.TestCase):
    def test_unione_e_orario_continuo(self):
        g = lambda sede, *t: dict(g="Lu", sede=sede, timbrature=list(t), minuti=480 if t else 0, nota="")
        a = dict(badge="1", cognome="Verdi", nome="Ugo", sede="Albinia", totale_stampato=0, giorni={"2026-11-02": g("Albinia")})
        m = dict(badge="9", cognome="Verdi", nome="Ugo", sede="Massa", totale_stampato=480, giorni={"2026-11-02": g("Massa", "07:00", "16:00")})
        u = A.unisci_sedi([m, a])
        self.assertEqual([(p["badge"], p["sede"], p["totale_stampato"]) for p in u], [("1", "Massa", 480)])
        self.assertFalse(T.analizza(["07:00", "16:00"], continuo=True)[0])
        self.assertTrue(T.analizza(["07:00"], continuo=True)[0])

    def test_il_pdf_di_una_sede_non_cancella_l_altra(self):
        p = lambda b, sede: dict(badge=b, cognome="C" + b, nome="N", sede=sede, giorni={}, totale_stampato=None)
        prima, A.DATI = A.DATI, Path(tempfile.mkdtemp())
        try:
            for persone in ([p("1", "Albinia")], [p("2", "Massa")], [p("3", "Massa")]):
                A.salva_cartellini(dict(mese="2026-11", stampato_il="2026-12-03", persone=persone), "x", "y")
            self.assertEqual(sorted(x["badge"] for x in A.cartellini("2026-11")["persone"]), ["1", "3"])
        finally:
            A.DATI = prima


class SchedaMago(unittest.TestCase):
    def test_costi_dall_anagrafica(self):
        import server as S
        v = lambda az, costo, dis=False: dict(azienda=az, nome="ROSSI MARIO", qualifica="TECN", categoria="", costo=costo, disabilitato=dis)
        schede = {"S1": [v("SICIET", 20), v("ICEM", 15)]}
        r = S.scheda_mago(["S1"], "Rossi Mario", "SICIET", schede, {"S1": {"SICIET": "2026-11-30", "ICEM": "2018-01-01"}})
        self.assertEqual([x["azienda"] for x in r[4]], ["SICIET"])
        r = S.scheda_mago([], "Mario Rossi", "SICIET", schede, {"S1": {"ICEM": "2026-02-01"}})
        self.assertEqual([x["costo"] for x in r[4]], [20, 15])


class Aggiunti(unittest.TestCase):
    def test_esente_senza_controlli_e_senza_doppioni(self):
        prima, A.DATI = A.DATI, Path(tempfile.mkdtemp())
        try:
            (A.DATI / "aggiunti.json").write_text('[{"cognome":"Neri","nome":"Eva","codici":[],"esente":true},'
                                                  '{"cognome":"Rossi","nome":"Mario","codici":["S1"]}]')
            a = A.aggiunti([dict(badge="7", cognome="Rossi", nome="Mario")])
        finally:
            A.DATI = prima
        self.assertEqual([p["cognome"] for p in a], ["Neri"])
        r = I.prospetto("2026-11", a, None, {}, {}, {}, oggi="2026-12-01")[0]
        self.assertEqual((r["giorni"], r["da_abbinare"], r["esente"]), ([], False, True))


class Assunzione(unittest.TestCase):
    def test_sabato_e_domenica_lavorati(self):
        persone = [dict(badge="1", cognome="Prova", nome="Uno")]
        giorno = lambda g, t: dict(g=g, timbrature=t, minuti=0, nota="", sede="Albinia")
        cart = dict(stampato_il="2026-12-01", persone=[dict(badge="1", totale_stampato=None, giorni={
            "2026-11-07": giorno("Sa", ["07:00", "12:00"]), "2026-11-14": giorno("Sa", ["07:18"]),
            "2026-11-21": giorno("Sa", []), "2026-11-28": giorno("Sa", ["07:00", "12:00"])})])
        p = I.prospetto("2026-11", persone, cart, {"1": dict(codici=["S1"])}, {("S1", "2026-11-28"): 5}, {},
                        oggi="2026-12-01")[0]
        G = {g["data"][-2:]: g for g in p["giorni"]}
        self.assertTrue(G["07"]["manca_rapportino"])
        self.assertFalse(G["07"]["manca_timbratura"])
        self.assertEqual(G["07"]["minuti_certi"], 300)
        self.assertTrue(G["14"]["manca_timbratura"])
        self.assertNotIn("21", G)
        self.assertEqual(G["28"]["stato"], "ok")

    def test_ore_della_scheda_paghe(self):
        import paghe as P
        self.assertEqual(P.ore_pagabili(["07:57", "12:02", "13:28", "17:36"]), 8)
        self.assertEqual(P.ore_pagabili(["08:05", "12:00", "13:30", "17:25"]), 8)
        self.assertEqual(P.ore_pagabili(["08:06", "12:00", "13:30", "17:24"]), 7)
        self.assertEqual(P.ore_pagabili(["07:00", "16:00"], massa=True), 8)
        self.assertEqual(P.ore_pagabili(["07:00", "12:00"], massa=True), 5)
        self.assertIsNone(P.ore_pagabili(["08:00", "17:30"]))
        self.assertIsNone(P.ore_pagabili(["07:18"], riposo=True))
        self.assertEqual(P.dividi(9.5, False, False), dict(ord=8, str=1.5, sab=0))
        self.assertEqual(P.dividi(5, True, False), dict(ord=0, str=0, sab=5))
        self.assertEqual(P.dividi(5, True, True), dict(ord=0, str=5, sab=0))

    def test_scheda_chiusa_non_si_modifica(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        import archivio as A
        import paghe as P
        with tempfile.TemporaryDirectory() as d, mock.patch.object(A, "DATI", Path(d)):
            g = {"2026-11-02": {"def": {"ord": "7,5"}, "nota": " x "}}
            P.registra("2026-11", "1", "salva", "", "t", g)
            self.assertEqual(P.archiviate("2026-11")["1"]["giorni"]["2026-11-02"], {"def": {"ord": 7.5}, "nota": "x"})
            self.assertRaises(ValueError, P.registra, "2026-11", "1", "chiudi", "", "t", g, {})
            P.registra("2026-11", "1", "chiudi", "Prova", "t", g, {})
            self.assertRaises(ValueError, P.registra, "2026-11", "1", "salva", "Prova", "t", {})
            P.registra("2026-11", "1", "riapri", "Prova", "t")
            self.assertNotIn("chiusa", P.archiviate("2026-11")["1"])
            self.assertRaises(ValueError, P.pulisci, "2026-11", {"2026-12-01": {}})
            self.assertRaises(ValueError, P.pulisci, "2026-11", {"2026-11-01": {"def": {"ord": 25}}})

    def test_prima_dell_assunzione_non_manca_niente(self):
        p = [dict(badge="1", cognome="Neri", nome="Eva", giorni={}, senza_cartellino=True, assunto="2026-11-04")]
        r = I.prospetto("2026-11", p, None, {"1": {"codici": ["S1"]}}, {("S1", "2026-11-02"): 8}, {}, oggi="2026-11-06")[0]
        self.assertEqual([g["data"][-2:] for g in r["giorni"]], ["02", "04", "05"])
        self.assertEqual(r["conta"]["rapportino"], 2)


BUSTA = """PAGINE: 2
--- pagina 1
CodicesAzienda RagionesSociale
000638 S.I.C.I.E.T. SRL
Filiale/Dipendenza
0000000002
Centro di costo : ALBINIA - IMP. TECNICI
PERIODOsDIsRETRIBUZIONE
Novembre 2026
0000002 ROSSI MARIO RSSMRA65B22G088G
DatasdisNascita DatasAssunzione DatasCessazione
IMP Livello B3
22-02-1965 03-06-1998
IMPIEGATO TECNICO
Part Time 50.00%
T.Determinato
Metalmeccanica Industria
--- pagina 2
0000002 ROSSI MARIO RSSMRA65B22G088G
Filiale/Dipendenza
"""


class Profilo(unittest.TestCase):
    def test_lettura_busta_e_livello_di_una_volta(self):
        import profilo as P
        periodo, persone = P.leggi_buste(BUSTA)
        p = persone[0]
        self.assertEqual((periodo, len(persone)), ("2026-11", 1))
        self.assertEqual((p["livello"], p["livello_ex"], p["ccnl"], p["mansione"], p["orario"]), ("B3", "7°", "Metalmeccanica Industria", "IMPIEGATO TECNICO", "Part time 50%"))
        self.assertEqual((p["contratto"], p["assunzione"], p["centro_costo"]), ("Tempo determinato", "1998-06-03", "ALBINIA - IMP. TECNICI"))
        self.assertEqual(P.EX_LIVELLO["C2"], "4°")
        with self.assertRaises(ValueError):
            P.leggi_buste("PAGINE: 1\n--- pagina 1\nniente")

    def test_nomi_troncati_dal_cedolino(self):
        import profilo as P
        self.assertTrue(P.stessa("Tabosa De Albuquerque Ezio Felipe", "TABOSA DE ALBUQUERQU EZIO FELIPE"))
        self.assertFalse(P.stessa("Rossi Mario", "Rossi Luca"))

    def test_proposto_e_modifica_manuale(self):
        import profilo as P
        prima, A.DATI = A.DATI, Path(tempfile.mkdtemp())
        try:
            P.salva_buste(*P.leggi_buste(BUSTA), "t", "x")
            pr = P.profilo("Rossi Mario", dict(tipo="timbra", sede="Albinia"))
            self.assertEqual((pr["campi"]["ruolo"]["valore"], pr["campi"]["sede_lavoro"]["valore"], pr["campi"]["timbra"]["valore"]), ("Tecnico", "Albinia", "Timbra"))
            self.assertEqual(pr["campi"]["ruolo"]["origine"], "proposto")
            P.salva_profilo("Rossi Mario", {"sede_lavoro": "Massa", "timbra": "Non timbra"}, "simone", "x")
            pr = P.profilo("Rossi Mario", dict(tipo="timbra"))
            self.assertEqual((pr["campi"]["sede_lavoro"]["valore"], pr["campi"]["sede_lavoro"]["origine"], pr["campi"]["timbra"]["valore"]), ("Massa", "modificato", "Non timbra"))
            P.salva_profilo("Rossi Mario", {"sede_lavoro": ""}, "simone", "x")                    # vuoto = torna alla proposta
            self.assertEqual(P.profilo("Rossi Mario")["campi"]["sede_lavoro"]["origine"], "proposto")
            with self.assertRaises(ValueError):
                P.salva_profilo("Rossi Mario", {"ruolo": "Pilota"}, "simone", "x")
            with self.assertRaises(ValueError):
                P.salva_profilo("Rossi Mario", {"stipendio": "1"}, "simone", "x")
        finally:
            A.DATI = prima


class Sicurezza(unittest.TestCase):
    def test_sigle_pos_e_scadenze(self):
        import sicurezza as S
        from datetime import date
        oggi = date(2026, 12, 16)
        comp = [("ABILITAZIONE PER LAVORI IN QUOTA E DPI 3 CAT", date(2026, 11, 12), date(2031, 11, 12)),
                ("ABILITAZIONE USO DPI VIE RESPIRATORE - APVR", date(2022, 3, 3), date(2027, 3, 3)),
                ("NOMINA PES", date(2022, 3, 7), None), ("QUALIFICA PREPOSTO", date(2026, 2, 20), date(2028, 2, 20)),
                ("ABILITAZIONE PLE", date(2018, 1, 8), date(2023, 1, 8)),            # scaduta: non va tra le sigle
                ("INFORMATIVA ISO 14001 - Ambiente e Sicurezza", date(2026, 11, 17), date(2027, 11, 17))]
        self.assertEqual(S.sigle_pos(comp, oggi), ["DPI3(vr+ia)", "PES", "PR"])
        self.assertEqual(S.stato(date(2026, 12, 1), oggi), "scaduto")
        self.assertEqual(S.stato(date(2027, 1, 20), oggi), "in scadenza")
        self.assertEqual(S.stato(date(2027, 6, 1), oggi), "valido")
        self.assertEqual(S.stato(None, oggi), "")
        self.assertEqual(S.aggiungi_mesi(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(S.aggiungi_mesi(date(2025, 5, 25), 24), date(2027, 5, 25))


if __name__ == "__main__":
    unittest.main()


class PagineDaHub(unittest.TestCase):
    """Le pagine di HR decise dall'HUB (X-Hub-Funzioni) valgono al posto degli elenchi locali."""
    def richiesta(self, funzioni=None, ip="127.0.0.1"):
        class R:
            headers = {} if funzioni is None else {"X-Hub-Funzioni": ",".join(sorted(funzioni))}
            client_address = (ip, 1)
        return R()

    def test_pagine(self):
        import server as S
        r = self.richiesta({"presenze", "paghe", "documenti"})
        self.assertTrue(S.puo_documenti(r) and not S.puo_ferie(r) and not S.puo_scheda(r))
        self.assertTrue(S.vede_costi("127.0.0.1", "x", S.funzioni_hub(r)))
        self.assertIsNone(S.limitato(r))
        solo_doc = self.richiesta({"documenti"})
        self.assertEqual(S.limitato(solo_doc), {"documenti"})
        self.assertTrue(S.consentito_a("/api/documenti", {"documenti"}) and not S.consentito_a("/api/ferie", {"documenti"}))
        self.assertFalse(S.consentito_a("/api/cartellini", {"documenti"}))
        self.assertFalse(S.vede_costi("127.0.0.1", "x", S.funzioni_hub(solo_doc)))

    def test_senza_hub_valgono_le_regole_locali(self):
        import server as S
        self.assertIsNone(S.funzioni_hub(self.richiesta(None)))
        self.assertIsNone(S.funzioni_hub(self.richiesta({"documenti"}, ip="10.10.60.20")))     # l'intestazione conta solo dal Mac mini
