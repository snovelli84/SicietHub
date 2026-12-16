"""Inquadramento del dipendente: sede di lavoro, ruolo, se timbra, mansione, livello.
Il livello, il CCNL, il centro di costo e la mansione si leggono dalle buste paga (PDF): del PDF si tiene solo questo,
mai importi, e il file non viene conservato. Sede, ruolo e «timbra» partono da un valore proposto e si possono cambiare:
la modifica vale più della proposta e resta nel registro."""
import re
import threading
from datetime import datetime

import archivio as A
import cartellini as C
import incrocio as I

# CCNL Metalmeccanica Industria (nuovo inquadramento del 2021): livello nuovo -> livello di una volta.
# C3 (ex 5°) e B1 (ex 5° super) non sono confermati dalle fonti consultate: verificare con il consulente paghe.
EX_LIVELLO = {"D1": "1° e 2°", "D2": "3°", "C1": "3° super", "C2": "4°", "C3": "5°", "B1": "5° super",
              "B2": "6°", "B3": "7°", "A1": "quadri"}
RUOLI = ("Direzione", "Amministrativo", "Tecnico", "Operatore sul campo", "Magazziniere")
TIMBRA = ("Timbra", "Non timbra", "Esente")           # esente = non timbra e non fa rapportini
SEDI = ("Albinia", "Massa", "Firenze", "Roma", "Giannutri")
PERIODICITA_VISITA = ("Annuale", "Biennale", "Triennale", "Quinquennale")
CAMPI = {"sede_lavoro": 40, "ruolo": 40, "timbra": 12, "mansione": 80, "visita_periodicita": 14, "nota": 300}
_blocco = threading.Lock()
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]


def chiave(nome):
    return " ".join(sorted(I.parole(nome)))


def _parola(a, b):
    """Stessa parola, anche se il cedolino la tronca (ALBUQUERQU / ALBUQUERQUE)."""
    return a == b or (min(len(a), len(b)) >= 8 and (a.startswith(b) or b.startswith(a)))


def stessa(a, b):
    ka, kb = I.parole(a), I.parole(b)
    if len(ka) > len(kb):
        ka, kb = kb, ka
    return len(ka) >= 2 and all(any(_parola(x, y) for y in kb) for x in ka)


# ---- lettura delle buste paga -------------------------------------------------------------------------------

def _pagina(pag):
    m = re.search(r"^(\d{7}) (.+?) ([A-Z]{6}\d\d[A-Z]\d\d[A-Z]\d{3}[A-Z])$", pag, re.M)
    if not m:
        return None
    r = [x.strip() for x in pag.split("\n")]
    i = next(k for k, x in enumerate(r) if x.startswith(m.group(1) + " "))
    vicine = r[i + 1:i + 8] + [""] * 3              # l'ordine delle righe cambia da pagina a pagina: si cerca per forma
    qual = next((x for x in vicine if re.match(r"^((OPE|IMP|QUA|DIR) (Livello|\d')|AOP\b|APP\b|Co\.Co)", x)), "")
    k = next((n for n, x in enumerate(vicine) if re.match(r"^\d\d-\d\d-\d{4} \d\d-\d\d-\d{4}", x)), None)
    date = re.match(r"^(\d\d-\d\d-\d{4}) (\d\d-\d\d-\d{4})(?: (\d\d-\d\d-\d{4}))?$", vicine[k]) if k is not None else None
    ruolo_riga = r"^((OPE|IMP|QUA|DIR) (Livello|\d')|AOP\b|APP\b|Co\.Co)"
    altre = [x for x in vicine[k + 1:k + 4] if x and not re.match(r"^(INPS|MINIMALE|LAVORATO|Giorni|Settimane|Datas|T\.Det|Part Time|\d)", x) and not re.match(ruolo_riga, x)] if k is not None else []
    mans = altre[0] if altre else ""
    azienda = re.search(r"CodicesAzienda RagionesSociale\n\d{6} (.+)", pag)
    cdc = re.search(r"^Centro di costo : (.+)$", pag, re.M)
    ccnl = re.search(r"^Metalmeccanica (\w+)$", pag, re.M)
    sede = re.search(r"^Filiale/Dipendenza\n\d+\n(.+)$", pag, re.M)
    per = re.search(r"^(\w+) (20\d\d)$", pag, re.M)
    pt = re.search(r"Part Time \d+(?:\.\d+)?%", pag)
    nuovo = re.match(r"^(OPE|IMP|QUA|DIR) Livello (\w\d)\b ?(.*)$", qual)
    vecchio = re.match(r"^(OPE|IMP|QUA|DIR) (\d)' Livello ?(.*)$", qual)
    liv = (nuovo or vecchio).group(2) if (nuovo or vecchio) else ""
    return dict(
        nome=m.group(2), codice_fiscale=m.group(3), azienda=azienda.group(1).strip() if azienda else "",
        categoria={"OPE": "Operaio", "IMP": "Impiegato", "QUA": "Quadro", "DIR": "Dirigente"}.get((nuovo or vecchio).group(1), "") if (nuovo or vecchio) else "",
        livello=liv if nuovo else (liv + "°" if liv else ""), livello_ex=EX_LIVELLO.get(liv, "") if nuovo else "",
        ccnl=("Metalmeccanica " + ccnl.group(1)) if ccnl else "", centro_costo=cdc.group(1).strip() if cdc else "",
        luogo_busta=sede.group(1).strip() if sede else "", mansione=mans,
        orario=(pt.group(0).replace("Part Time", "Part time").replace(".00", "") if pt else ""), qualifica_busta=qual,
        contratto=("Tempo determinato" if re.search(r"^T\.Determinato$|Determinato", pag, re.M) else "Apprendistato" if re.search(r"Appr", qual) else
                   "Collaborazione (Co.Co.Co)" if "Co.Co" in qual else "Tempo indeterminato" if liv else ""),
        assunzione="-".join(reversed(date.group(2).split("-"))) if date else "",
        _periodo=f"{per.group(2)}-{MESI.index(per.group(1).lower()) + 1:02d}" if per and per.group(1).lower() in MESI else "")


def leggi_buste(testo):
    """-> (periodo 'AAAA-MM', [persone]). Una persona compare su più pagine: i campi si completano a vicenda."""
    persone, periodo = {}, ""
    for pag in re.split(r"^--- pagina \d+$", testo, flags=re.M)[1:]:
        p = _pagina(pag)
        if not p:
            continue
        periodo = periodo or p.pop("_periodo")
        p.pop("_periodo", None)
        q = persone.setdefault(p["codice_fiscale"], p)
        for k, v in p.items():
            q[k] = q[k] or v
    if not persone:
        raise ValueError("Non trovo buste paga in questo PDF (serve il PDF del cedolino Zucchetti).")
    return periodo, list(persone.values())


def salva_buste(periodo, persone, chi, da):
    with _blocco:
        d = A._leggi("buste.json", {"persone": {}})
        for p in persone:
            k = p["codice_fiscale"]
            if k in d["persone"] and d["persone"][k].get("periodo", "") > periodo:
                continue                      # non si sostituisce una busta più recente con una più vecchia
            d["persone"][k] = dict(p, periodo=periodo)
        A._scrivi("buste.json", d)
        A._storico(azione="buste", periodo=periodo, persone=len(persone), operatore=chi, postazione=da)
    return len(persone)


def busta(nome, codice_fiscale=""):
    """La busta più recente della persona: per codice fiscale se lo abbiamo (Quartaevo), altrimenti per nome."""
    tutte = A._leggi("buste.json", {"persone": {}})["persone"]
    if codice_fiscale and codice_fiscale in tutte:
        return tutte[codice_fiscale]
    trovate = [b for b in tutte.values() if stessa(nome, b["nome"])]
    return trovate[0] if len(trovate) == 1 else None


# ---- valori proposti e modifiche ----------------------------------------------------------------------------

def _ruolo_proposto(b):
    c, m = (b.get("centro_costo") or "").upper(), (b.get("mansione") or "").lower()
    if "AMMINISTRATORE" in c or "Co.Co" in (b.get("qualifica_busta") or ""):
        return "Direzione"
    if "AMMINISTRATIV" in c or "amministrativ" in m:
        return "Amministrativo"
    if "MAGAZZINIER" in c or "magazzinier" in m:
        return "Magazziniere"
    if "TECNIC" in c or "tecnic" in m or b.get("categoria") == "Impiegato":
        return "Tecnico"
    return "Operatore sul campo" if b else ""


def _sede_proposta(b):
    c, l = (b.get("centro_costo") or "").upper(), (b.get("luogo_busta") or "").upper()
    for s in SEDI:
        if s.upper() in c or s.upper() in l:
            return s
    return "Albinia" if "PUGLIA" in l else ""


def _timbra_proposto(riga):
    return {"timbra": "Timbra", "amministrativo": "Timbra", "non timbra": "Non timbra", "esente": "Esente"}.get((riga or {}).get("tipo", ""), "")


def profilo(nome, riga_anagrafica=None, cf=""):
    """-> dict con le informazioni della persona e, per ogni campo modificabile, il valore e da dove viene."""
    b = busta(nome, cf)
    manuale = next((v for k, v in A._leggi("profili.json", {}).items() if stessa(nome, v.get("nome", k))), {})
    riga = riga_anagrafica or {}
    proposti = dict(sede_lavoro=(_sede_proposta(b) if b else "") or (riga.get("sede") or "").split(" e ")[0],
                    ruolo=_ruolo_proposto(b) if b else "", timbra=_timbra_proposto(riga), mansione=(b or {}).get("mansione", ""),
                    visita_periodicita={"Operaio": "Annuale", "Impiegato": "Biennale"}.get((b or {}).get("categoria", ""), ""), nota="")
    campi = {k: dict(valore=manuale.get(k) if manuale.get(k) not in (None, "") else proposti[k],
                     origine="modificato" if manuale.get(k) not in (None, "") else "proposto" if proposti[k] else "")
             for k in CAMPI}
    livello = {}
    if b:
        livello = dict(livello=b["livello"], livello_ex=b.get("livello_ex", ""), ccnl=b["ccnl"], categoria=b["categoria"],
                       centro_costo=b["centro_costo"], contratto=b["contratto"], orario=b.get("orario", ""), azienda=b["azienda"], periodo=b["periodo"],
                       qualifica_busta=b["qualifica_busta"])
    return dict(campi=campi, buste=livello or None, modificato=manuale.get("modificato"), opzioni=dict(ruolo=list(RUOLI), timbra=list(TIMBRA), sede_lavoro=list(SEDI), visita_periodicita=list(PERIODICITA_VISITA)))


def salva_profilo(nome, valori, chi, da):
    """valori: {campo: testo}; testo vuoto = torna al valore proposto. Si registra chi ha cambiato cosa."""
    nome = (nome or "").strip()[:80]
    if len(I.parole(nome)) < 2:
        raise ValueError("Persona non valida.")
    nuovi = {}
    for k, v in (valori or {}).items():
        if k not in CAMPI:
            raise ValueError("Campo sconosciuto.")
        v = re.sub(r"\s+", " ", str(v or "")).strip() if k != "nota" else str(v or "").strip()
        if len(v) > CAMPI[k]:
            raise ValueError(f"«{k}» è troppo lungo.")
        if k == "ruolo" and v and v not in RUOLI:
            raise ValueError("Ruolo non previsto.")
        if k == "visita_periodicita" and v and v not in PERIODICITA_VISITA:
            raise ValueError("Periodicità non prevista.")
        if k == "timbra" and v and v not in TIMBRA:
            raise ValueError("Valore non previsto per «timbra».")
        nuovi[k] = v
    with _blocco:
        tutti = A._leggi("profili.json", {})
        k = next((x for x, v in tutti.items() if stessa(nome, v.get("nome", x))), chiave(nome))
        prima = tutti.get(k, dict(nome=nome))
        dopo = dict(prima, **nuovi, nome=prima.get("nome", nome),
                    modificato=dict(da=chi or da, quando=datetime.now().isoformat(timespec="seconds")))
        tutti[k] = {x: y for x, y in dopo.items() if y not in ("", None)} | dict(nome=dopo["nome"], modificato=dopo["modificato"])
        A._scrivi("profili.json", tutti)
        A._storico(azione="profilo", persona=nome, prima={x: prima.get(x) for x in nuovi}, dopo=nuovi, operatore=chi, postazione=da)


def da_pdf(contenuto):
    return leggi_buste(C.testo_pdf(contenuto))
