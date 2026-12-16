"""Prepara le bozze di POS per S2059, S2058, S2057 dai dati reali di Apertura Commessa (cliente, capo, offerta letta a mano, team) e dalle anagrafiche di Mago.
Ciò che non è nei dati (squadra, date, mezzi) resta vuoto e compare tra i controlli. Uso: python strumenti/importa_commesse.py"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pos import clienti, commesse, db, modello          # noqa: E402

CHI = "Importazione prova (Claude)"
F13 = dict(id="trasporto-attrezzature-stoccaggi-depositi-ecc", fase="FASE 1 e 3", titolo="Trasporto attrezzature, stoccaggi, depositi, ecc., abbandono del sito")


def scheda(fase, titolo, blocchi):
    return dict(id=fase.lower().replace(" ", "-"), fase=fase, titolo=titolo, blocchi=blocchi, rischi_esclusi=[])


def lav(nome, fase, qual="Impiegato"):
    return dict(nome=nome, qualifica=qual, fase=fase, periodicita="")


PIANO = {
    "S2059": dict(
        cantiere=dict(modo="committente", committente=dict(nome="Consorzio Riunito Strade Vicinali Comune di Orbetello", indirizzo="c/o Comune di Orbetello – Ufficio Agricoltura, Orbetello (GR)", tel="", cf=""),
                      ubicazione="Loc. Bagnacci, Orbetello (GR)", oggetto="FORNITURA E POSA IN OPERA PUNTO LUCE STRADALE AD ENERGIA SOLARE – LOC. BAGNACCI",
                      lavori="Fornitura e posa in opera di punto luce stradale ad energia solare: proiettore stradale 12V con kit fotovoltaico su palo di sostegno zincato, plinto in c.a. posizionato fuori terra"),
        lavorazioni=[dict(n="1", descrizione="Delimitazione dell'area di intervento e scarico dei materiali", note=""),
                     dict(n="2", descrizione="Fornitura e posa punto luce stradale ad energia solare", note="Posizionamento del palo zincato sul plinto in c.a.\nMontaggio proiettore stradale 12V e kit fotovoltaico\nCollegamenti elettrici e verifica di funzionamento"),
                     dict(n="3", descrizione="Sgombero e pulizia dell'area. Abbandono del cantiere", note="")],
        schede=[scheda("FASE 1 e 3", F13["titolo"], ["autocarro-o-furgone", "spostamento-dei-materiali"]),
                scheda("FASE 2", "Fornitura e posa punto luce stradale ad energia solare", ["attrezzature-manuali", "utensili-elettrici-portatili", "scale-a-mano", "lavori-in-quota", "impiego-della-piattaforma"])],
        attivita=dict(addetti="2", turni="dalle 8.00 alle 12.00 e dalle 13.30 alle 17.30", durata="", note="Scavi, rinterri e opere murarie (plinto in c.a.) sono esclusi dall'offerta e restano a carico del Committente."),
        lavoratori=[lav("PAOLO CENSINI", "Controllo lavori")]),
    "S2058": dict(
        cantiere=dict(modo="committente", committente=None, ubicazione="Cantiere Soc. Agricola La Capitana – Str. Privata Cirio snc, Monte Argentario (GR)",
                      oggetto="FORNITURA MANUFATTO IN C.A.V. OMOLOGATO ENEL E CABINA UTENTE – CANTIERE SOC. AGRICOLA LA CAPITANA",
                      lavori="Fornitura e posizionamento di cabina Enel DG 2061 ed. 9 e di cabina utente MT/BT in c.a.v., con relative vasche di fondazione e impianti interni"),
        lavorazioni=[dict(n="1", descrizione="Delimitazione dell'area di scarico e verifica dell'accessibilità", note=""),
                     dict(n="2", descrizione="Consegna e posizionamento dei manufatti in c.a.v.", note="Scarico dall'automezzo del trasportatore\nPosizionamento delle vasche di fondazione e delle cabine sul piano di appoggio predisposto dal Committente"),
                     dict(n="3", descrizione="Sgombero e pulizia dell'area. Abbandono del cantiere", note="")],
        schede=[scheda("FASE 1 e 3", F13["titolo"], ["autocarro-o-furgone", "spostamento-dei-materiali"]),
                scheda("FASE 2", "Consegna e posizionamento dei manufatti in c.a.v.", ["autocarro-o-furgone", "spostamento-dei-materiali", "attrezzature-manuali"])],
        attivita=dict(addetti="2", turni="dalle 8.00 alle 12.00 e dalle 13.30 alle 17.30", durata="", note="La consegna e il posizionamento da parte del trasportatore sono compresi nell'offerta se il luogo è accessibile per lo scarico."),
        lavoratori=[lav("GIACOMO PICCIOLINI", "Controllo lavori")]),
    "S2057": dict(
        cantiere=dict(modo="appaltatrice", committente="ACQUEDOTTO DEL FIORA", ubicazione="Area E.S.I.I. Costa – Lotto 1 (impianti Acquedotto del Fiora)",
                      oggetto="MANUTENZIONE IMPIANTI SU APPARECCHIATURE ELETTROMECCANICHE ELETTRICHE E TELECONTROLLO – LOTTO 1 AREA E.S.I.I. COSTA",
                      lavori="Manutenzione impianti su apparecchiature elettromeccaniche, elettriche e telecontrollo – Lotto 1, Area E.S.I.I. Costa"),
        lavorazioni=[dict(n="1", descrizione="Presa in consegna dell'area di lavoro e delimitazione", note=""),
                     dict(n="2", descrizione="Manutenzione ordinaria e straordinaria degli impianti", note="Impianti elettromeccanici ed elettrici\nApparecchiature di telecontrollo"),
                     dict(n="3", descrizione="Sgombero e pulizia dell'area. Abbandono del cantiere", note="")],
        schede=[scheda("FASE 1 e 3", F13["titolo"], ["autocarro-o-furgone", "spostamento-dei-materiali"]),
                scheda("FASE 2", "Manutenzione impianti elettromeccanici, elettrici e telecontrollo", ["disattivazione-alimentazione", "attrezzature-manuali", "utensili-elettrici-portatili", "scale-a-mano", "lavoro-in-spazio"])],
        attivita=dict(addetti="3", turni="dalle 8.00 alle 12.00 e dalle 13.30 alle 17.30", durata="", note=""),
        lavoratori=[lav("GIUSEPPE PENNISI", "Controllo lavori")]),
}


def costruisci(cod):
    s = commesse.scheda(cod)
    d = modello.nuovo(s, CHI)
    p = PIANO[cod]
    c = d["cantiere"]
    cliente = clienti.unico(s["dati"]["cliente"])
    if cod == "S2058":
        c["committente"] = dict(modello.PARTE, **(cliente or {}))
    elif cod == "S2057":
        c["committente"] = dict(modello.PARTE, **(clienti.unico("ACQUEDOTTO DEL FIORA") or dict(nome="ACQUEDOTTO DEL FIORA S.P.A.")))
        c["appaltatrice"] = dict(modello.PARTE, **(cliente or {}))
    for k, v in p["cantiere"].items():
        if k == "committente" and v is None or (k == "committente" and isinstance(v, str)):
            continue
        c[k] = dict(modello.PARTE, **v) if isinstance(v, dict) else v
    if c["modo"] == "committente":
        c["appaltatrice"] = dict(modello.PARTE)
    c["capocantiere"] = c["responsabile_commessa"] = s["dati"]["capo"]
    c["documento"] = f'POS_{cod} {s["dati"]["cliente"]} {s["dati"]["breve"]}'.replace("'", "")
    c["revisione"], c["data"] = "Rev 00", date.today().isoformat()
    for k in ("lavorazioni", "schede", "attivita", "lavoratori"):
        d[k] = p[k]
    d["modello_corpo"] = "siciet"
    d["profilo_sito"] = "libero"
    d["capitolo4"] = dict(intro="", testo="")
    return d


if __name__ == "__main__":
    for cod in PIANO:
        if db.leggi(cod):
            print(cod, "esiste già: non sovrascritto")
            continue
        d = costruisci(cod)
        print(cod, "salvato rev", db.salva(cod, d, 0, CHI))
