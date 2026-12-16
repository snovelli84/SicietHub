"""Archivi piccoli in JSON: squadre salvate, profili dei siti dei committenti, libreria dei blocchi di rischio."""
import json
import os
import threading
import uuid
from pathlib import Path

DATI = Path(__file__).resolve().parent.parent / "dati"
_blocco = threading.Lock()


def leggi(nome):
    return json.loads((DATI / nome).read_text(encoding="utf-8"))


def scrivi(nome, dati):
    tmp = (DATI / nome).with_suffix(".tmp")
    tmp.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DATI / nome)


def squadre():
    return leggi("squadre.json")["squadre"]


def salva_squadra(nome, persone, id_=None):
    nome = " ".join(str(nome or "").split())[:60]
    persone = [" ".join(str(p).split())[:80] for p in persone if str(p).strip()][:60]
    if not nome or not persone:
        raise ValueError("Una squadra ha un nome e almeno una persona.")
    with _blocco:
        d = leggi("squadre.json")
        s = next((x for x in d["squadre"] if x["id"] == id_), None) if id_ else next((x for x in d["squadre"] if x["nome"].lower() == nome.lower()), None)
        if s is None:
            s = dict(id=uuid.uuid4().hex[:8]); d["squadre"].append(s)
        s.update(nome=nome, persone=persone)
        scrivi("squadre.json", d)
    return s


def elimina_squadra(id_):
    with _blocco:
        d = leggi("squadre.json")
        d["squadre"] = [x for x in d["squadre"] if x["id"] != id_]
        scrivi("squadre.json", d)
