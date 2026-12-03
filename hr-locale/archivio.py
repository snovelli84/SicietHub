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
PERSONA = r"\d{1,20}"                          # badge Sfera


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
    return _leggi(f"mesi/{mese}.json", None)


def salva_cartellini(c, operatore, postazione):
    with _blocco:
        c["caricato_il"] = datetime.now().isoformat(timespec="seconds")
        vecchio = DATI / "mesi" / f"{c['mese']}.json"
        if vecchio.exists():                             # si tiene la versione precedente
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
