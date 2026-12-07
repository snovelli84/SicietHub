"""Dati di SICIET HR in data/ (leggibile solo da questo utente): cartellini per mese, abbinamenti, causali con storico."""
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

from incrocio import CAUSALI

DATI = Path(__file__).resolve().parent / "data"
_blocco = threading.Lock()
PERSONA = r"\d{1,20}|M-\w{1,12}"              # badge Sfera, oppure M-codice Mago per chi non timbra


def _leggi(nome, vuoto):
    try:
        return json.loads((DATI / nome).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return vuoto


def _scrivi(nome, dati):
    f = DATI / nome
    f.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(DATI, 0o700)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(f)


def _storico(**voce):
    with open(DATI / "storico.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(quando=datetime.now().isoformat(timespec="seconds"), **voce), ensure_ascii=False) + "\n")
    os.chmod(DATI / "storico.jsonl", 0o600)


def mesi():
    return sorted((f.stem for f in (DATI / "mesi").glob("*.json")), reverse=True)


def cartellini(mese):
    if not re.fullmatch(r"\d{4}-\d\d", mese or ""):
        raise ValueError("Mese non valido.")
    c = _leggi(f"mesi/{mese}.json", None)
    return c and dict(c, persone=unisci_sedi(c["persone"]))


def unisci_sedi(persone):
    """Chi ha un cartellino in tutte e due le sedi è una persona sola: resta il badge del primo (Albinia),
    per ogni giorno valgono le timbrature di dove ha timbrato."""
    out, per_nome = [], {}
    for p in sorted(persone, key=lambda p: p.get("sede", "Albinia")):
        chiave = (p["cognome"].lower(), p["nome"].lower())
        q = per_nome.get(chiave)
        if q is None or p.get("sede", "Albinia") in q["_sedi"]:         # omonimi nella stessa sede restano distinti
            q = per_nome[chiave] = dict(p, giorni=dict(p["giorni"]), _sedi={p.get("sede", "Albinia")})
            out.append(q)
            continue
        q["_sedi"].add(p.get("sede", "Albinia"))
        for d, g in p["giorni"].items():
            v = q["giorni"].get(d)
            if v is None or (g["timbrature"] and not v["timbrature"]):
                q["giorni"][d] = g
            elif g["timbrature"]:
                q["giorni"][d] = dict(v, timbrature=sorted(v["timbrature"] + g["timbrature"]), minuti=v["minuti"] + g["minuti"])
        somma = (q["totale_stampato"], p["totale_stampato"])
        q["totale_stampato"] = None if None in somma else sum(somma)
    for q in out:
        del q["_sedi"]
        luoghi = {g.get("sede", "Albinia") for g in q["giorni"].values() if g["timbrature"]}
        q["sede"] = " e ".join(sorted(luoghi)) or q.get("sede", "Albinia")
    return out


def salva_cartellini(c, operatore, postazione):
    with _blocco:
        c["caricato_il"] = datetime.now().isoformat(timespec="seconds")
        vecchio = DATI / "mesi" / f"{c['mese']}.json"
        if vecchio.exists():                             # si tiene la versione precedente
            nuove = {p.get("sede", "Albinia") for p in c["persone"]}
            prima = _leggi(f"mesi/{c['mese']}.json", None)     # il PDF di una sede non cancella l'altra
            altre = [dict(p, stampato_il=p.get("stampato_il") or prima.get("stampato_il", ""))
                     for p in prima["persone"] if p.get("sede", "Albinia") not in nuove]
            c = dict(c, persone=altre + c["persone"])
            (DATI / "copie").mkdir(exist_ok=True)
            vecchio.replace(DATI / "copie" / f"{c['mese']}-{datetime.now():%Y%m%d-%H%M%S}.json")
        _scrivi(f"mesi/{c['mese']}.json", c)
        _storico(azione="cartellini", mese=c["mese"], persone=len(c["persone"]), operatore=operatore, postazione=postazione)


def riepilogo(mese):
    return _leggi(f"riepiloghi/{mese}.json", None)


def salva_riepilogo(r, operatore, postazione):
    with _blocco:
        r["caricato_il"] = datetime.now().isoformat(timespec="seconds")
        vecchio = DATI / "riepiloghi" / f"{r['mese']}.json"
        if vecchio.exists():
            (DATI / "copie").mkdir(exist_ok=True)
            vecchio.replace(DATI / "copie" / f"riepilogo-{r['mese']}-{datetime.now():%Y%m%d-%H%M%S}.json")
        _scrivi(f"riepiloghi/{r['mese']}.json", r)
        _storico(azione="riepilogo", mese=r["mese"], persone=len(r["persone"]), operatore=operatore, postazione=postazione)


def persone():
    return _leggi("persone.json", {})


def salva_persona(badge, codici, amministrativo, operatore, postazione, azienda=None):
    if not re.fullmatch(PERSONA, str(badge)) or not all(re.fullmatch(r"[\w\-]{1,20}", c) for c in codici) or len(codici) > 5:
        raise ValueError("Dati non validi.")
    with _blocco:
        p = persone()
        azienda = azienda or p.get(str(badge), {}).get("azienda", "siciet")
        if azienda not in ("siciet", "icem"):
            raise ValueError("Dati non validi.")
        p[str(badge)] = dict(codici=codici, amministrativo=bool(amministrativo), azienda=azienda)
        _scrivi("persone.json", p)
        _storico(azione="persona", badge=str(badge), codici=codici, amministrativo=bool(amministrativo), azienda=azienda, operatore=operatore, postazione=postazione)


def aggiunti(presenti):
    """Dipendenti inseriti a mano (data/aggiunti.json) perché non hanno né cartellino né rapportini nel periodo.
    esente: non timbra e non fa rapportini, nessun controllo. Chi è già in elenco non si ripete."""
    badge = {p["badge"] for p in presenti}
    nomi = {" ".join(sorted(f'{p["cognome"]} {p["nome"]}'.lower().split())) for p in presenti}
    out = []
    for a in _leggi("aggiunti.json", []):
        chiave = " ".join(sorted(f'{a["cognome"]} {a["nome"]}'.lower().split()))
        b = "M-" + (a["codici"][0] if a["codici"] else re.sub(r"\W", "", chiave)[:12])
        if b not in badge and chiave not in nomi:
            out.append(dict(badge=b, cognome=a["cognome"], nome=a["nome"], codici=a["codici"], esente=bool(a.get("esente")),
                            giorni={}, totale_stampato=None, senza_cartellino=True))
    return out


def causali():
    return _leggi("causali.json", {})


def salva_causale(badge, data, causale, nota, operatore, postazione):
    if not re.fullmatch(PERSONA, str(badge)) or not re.fullmatch(r"\d{4}-\d\d-\d\d", str(data)) or causale not in ("",) + CAUSALI:
        raise ValueError("Dati non validi.")
    with _blocco:
        c = causali()
        k = f"{badge}|{data}"
        if causale:
            c[k] = dict(causale=causale, nota=str(nota or "")[:200], operatore=operatore)
        else:
            c.pop(k, None)
        _scrivi("causali.json", c)
        _storico(azione="causale", chiave=k, causale=causale, nota=str(nota or "")[:200], operatore=operatore, postazione=postazione)
