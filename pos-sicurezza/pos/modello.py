"""Struttura del POS e controlli prima della firma."""
from datetime import date

from . import clienti, persone
from .db import CFG

FASI_BASE = ["Delimitazione dell'area di cantiere", "", "Sgombero e pulizia dell'area. Abbandono del cantiere"]
PARTE = dict(nome="", indirizzo="", tel="", cf="")


def _impiegato(nome):
    p = persone.per_nome(nome)
    return bool(p and p["qualifica"] == "Impiegato")


def nuovo(scheda, chi):
    """POS di partenza dai dati della commessa (Apertura). Il cliente di SICIET è di solito l'impresa appaltatrice (il committente dell'opera è un altro):
    si può cambiare con «modo». Tutto resta modificabile."""
    d = scheda["dati"]
    az = CFG["azienda"]
    cliente = clienti.unico(d.get("cliente", "")) or dict(PARTE, nome=d.get("cliente", ""))
    capo = d.get("capo", "")
    try:
        imp = _impiegato(capo) if capo else False
    except Exception:                                      # noqa: BLE001
        imp = False
    return dict(
        cantiere=dict(modo="appaltatrice", committente=dict(PARTE), appaltatrice=dict(cliente), ubicazione="", oggetto=d.get("lavoro", "") or d.get("breve", ""),
                      lavori=d.get("breve", ""), data_inizio="", documento=f'POS_{scheda["codice"]}_{d.get("breve", "")}'.strip("_ "), revisione="Rev 00",
                      data=date.today().isoformat(), responsabile_commessa=capo, capocantiere="", tel_capocantiere="", coordinatore_esecuzione="",
                      coordinatore_progettazione="", responsabile_procedimento=""),
        lavorazioni=[dict(n=str(i + 1), descrizione=t or d.get("lavoro", "") or d.get("breve", ""), note="") for i, t in enumerate(FASI_BASE)],
        schede=[], attivita=dict(addetti="", turni="", durata="", note=""), profilo_sito="", capitolo4=dict(intro="", testo=""),
        lavoratori=[dict(nome=capo, qualifica="", fase="Controllo lavori" if imp else "1, 2, 3", periodicita="")] if capo else [],
        sigle_escluse=[], mezzi=[], attrezzature=[], note="")


def migra(dati):
    """Porta alla struttura attuale le bozze salvate con quella precedente (v0.1: «committente» = cliente di Apertura, «schede_fasi» = fasi intere
    della libreria). Non perde nulla e si può ripetere; il risultato viene salvato solo al prossimo salvataggio."""
    from . import archivi
    c = dati.setdefault("cantiere", {})
    if "modo" not in c:                                        # v0.1: il cliente di Apertura stava in «committente»
        vecchio = c.get("committente")
        c["modo"] = "appaltatrice"
        c["appaltatrice"] = dict(PARTE, nome=vecchio) if isinstance(vecchio, str) and vecchio else dict(PARTE)
        c["committente"] = dict(PARTE)
        c.setdefault("responsabile_commessa", c.get("capocantiere", ""))
        c["capocantiere"] = ""                                 # era solo il capo commessa messo di default
        for k in ("impresa_affidataria", "impresa_esecutrice"):
            c.pop(k, None)
    for k in ("committente", "appaltatrice"):
        v = c.get(k)
        c[k] = dict(PARTE, nome=v) if isinstance(v, str) else dict(PARTE, **(v if isinstance(v, dict) else {}))
    for k in ("responsabile_commessa", "capocantiere", "tel_capocantiere", "ubicazione", "data_inizio", "coordinatore_esecuzione", "coordinatore_progettazione", "responsabile_procedimento"):
        c.setdefault(k, "")
    if "schede" not in dati:
        modelli = {m["id"]: m for m in archivi.leggi("libreria.json")["modelli_fase"]}
        dati["schede"] = [dict(id=m["id"], fase=m["fase"], titolo=m["titolo"], blocchi=list(m["blocchi"])) for i in dati.get("schede_fasi", []) if (m := modelli.get(i))]
    dati.pop("schede_fasi", None)
    dati.setdefault("modello_corpo", "cliente" if dati.get("profilo_sito", "").startswith("nuovo-pignone") else "siciet")
    dati.setdefault("profilo_sito", "")
    dati.setdefault("capitolo4", dict(intro="", testo=""))
    dati.setdefault("sigle_escluse", [])
    dati.setdefault("lavorazioni", [])
    dati.setdefault("attivita", dict(addetti="", turni="", durata="", note=""))
    for k in ("lavoratori", "mezzi", "attrezzature"):
        dati.setdefault(k, [])
    if c["appaltatrice"].get("nome") and not c["appaltatrice"].get("indirizzo"):
        try:                                                   # il cliente di Mago, se c'è uno solo con quel nome
            trovato = clienti.unico(c["appaltatrice"]["nome"])
            if trovato:
                c["appaltatrice"] = dict(trovato)
        except Exception:                                      # noqa: BLE001
            pass
    return dati


def arricchisci(dati, oggi=None):
    """Aggiunge a ogni lavoratore i dati di Quartaevo (assunzione, qualifica, visita, sigle, ruoli proposti). Non salva nulla."""
    out = []
    for l in dati.get("lavoratori", []):
        p = persone.per_nome(l["nome"])
        per = l.get("periodicita") or ({"Operaio": "Annuale", "Impiegato": "Biennale"}.get(p["qualifica"], "") if p else "")
        s = persone.scheda(p, per, oggi) if p else None
        out.append(dict(l, trovato=bool(s), periodicita_effettiva=per, dati=s))
    return out


def ha_ruolo(l, ruolo):
    """Ruolo di sicurezza del lavoratore: quello deciso a mano, altrimenti quello proposto dalle qualifiche di Quartaevo."""
    if (l.get("ruoli") or {}).get(ruolo) is not None:
        return bool(l["ruoli"][ruolo])
    return bool(l.get("trovato") and l["dati"]["ruoli_proposti"][ruolo])


def controlli(dati, lavoratori=None, oggi=None):
    """Elenco di segnalazioni (gravita: 'bloccante' | 'attenzione') da rivedere prima della firma."""
    oggi = oggi or date.today()
    c = dati.get("cantiere", {})
    ris = []
    ag = lambda g, t: ris.append(dict(gravita=g, testo=t))
    com, app = c.get("committente", {}), c.get("appaltatrice", {})
    if not (com.get("nome") or "").strip():
        ag("bloccante", "Manca il committente dell'opera.")
    elif not (com.get("indirizzo") or "").strip() or not (com.get("cf") or "").strip():
        ag("attenzione", "Del committente mancano indirizzo o codice fiscale.")
    if c.get("modo") == "appaltatrice":
        if not (app.get("nome") or "").strip():
            ag("bloccante", "Manca l'impresa appaltatrice.")
        elif not (app.get("indirizzo") or "").strip() or not (app.get("cf") or "").strip():
            ag("attenzione", "Dell'impresa appaltatrice mancano indirizzo o codice fiscale.")
    for campo, nome in (("ubicazione", "l'ubicazione del cantiere"), ("tel_capocantiere", "il telefono del capocantiere"), ("data_inizio", "la data di inizio lavori")):
        if not (c.get(campo) or "").strip():
            ag("attenzione", f"Manca {nome}.")
    if not (c.get("capocantiere") or "").strip():
        ag("bloccante", "Manca il capocantiere (da scegliere tra i lavoratori).")
    elif not any(l["nome"] == c["capocantiere"] for l in dati.get("lavoratori", [])):
        ag("attenzione", f'Il capocantiere ({c["capocantiere"]}) non è tra i lavoratori del POS.')
    if not any(s.get("blocchi") for s in dati.get("schede", [])):
        ag("bloccante", "Nessuna scheda di fase con attività e rischi: mancano le tabelle dei rischi.")
    if not (dati.get("capitolo4") or {}).get("testo"):
        ag("attenzione", "Capitolo 4 (organizzazione di cantiere ed emergenza) vuoto: scegli il profilo del sito.")
    if not dati.get("lavoratori"):
        ag("bloccante", "Nessun lavoratore indicato.")
    lav = lavoratori if lavoratori is not None else arricchisci(dati, oggi)
    for l in lav:
        if not l["trovato"]:
            ag("attenzione", f'{l["nome"]}: non trovato in Quartaevo (dipendente in forza?), mancano visita e abilitazioni.')
            continue
        s = l["dati"]
        if not s["visita"]:
            ag("bloccante", f'{s["nome"]}: nessuna visita medica registrata.')
        elif s["visita_stato"] == "scaduto":
            ag("bloccante", f'{s["nome"]}: visita medica scaduta il {s["visita_prossima"]}.')
        elif s["visita_stato"] == "in scadenza":
            ag("attenzione", f'{s["nome"]}: visita medica in scadenza il {s["visita_prossima"]}.')
        if s["abilitazioni_scadute"]:
            ag("attenzione", f'{s["nome"]}: abilitazioni scadute ({", ".join(s["abilitazioni_scadute"])}).')
    for ruolo, testo, grav in (("preposto", "Nessun preposto tra i lavoratori.", "bloccante"), ("primo_soccorso", "Nessun addetto al primo soccorso tra i lavoratori.", "attenzione"),
                               ("antincendio", "Nessun addetto antincendio tra i lavoratori.", "attenzione")):
        if lav and not any(ha_ruolo(l, ruolo) for l in lav):
            ag(grav, testo)
    if not dati.get("mezzi") and not dati.get("attrezzature"):
        ag("attenzione", "Nessun mezzo né attrezzatura indicati (Allegato 3).")
    return ris
