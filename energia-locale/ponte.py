"""Ponte verso il servizio Cloudflare, sempre in uscita dal Mac mini (nessuna porta aperta verso l'esterno).

- la coda delle letture inviate da /letture/ resta su Cloudflare e si legge da lì;
- PRIMA del passaggio (manca data/passaggio.json) su Cloudflare si legge soltanto;
- DOPO il passaggio si possono accettare/modificare/rifiutare le letture, e le letture registrate in sede tornano
  fuori, perché /letture/ mostri sempre l'ultima corretta. Di tutto il resto fuori non va niente."""
import hashlib
import json
import subprocess
import urllib.error
import urllib.request

import archivio as A

PASSAGGIO = A.DB.parent / "passaggio.json"
INVIATO = A.DB.parent / "inviato.json"
RIMANDATE = ("letture_fv", "acqua_letture", "gas_letture")      # le sole voci «base» che tornano su Cloudflare


def attivo():
    return PASSAGGIO.exists()


def indirizzo():
    import re
    html = (A.DB.parent.parent.parent / "energia" / "index.html").read_text(encoding="utf-8")
    return re.search(r'\n  api:"(https://[^"]+)",', html).group(1).rstrip("/")


def _password():
    r = subprocess.run(["security", "find-generic-password", "-s", "energia-archivio", "-w"], capture_output=True, text=True, timeout=15)
    if r.returncode:
        raise RuntimeError("Password non trovata nel Portachiavi (voce «energia-archivio»).")
    return r.stdout.rstrip("\n")


def chiama(percorso, corpo=None):
    """(codice, risposta) dal servizio Cloudflare; GET se non c'è corpo."""
    intest = {"X-Password": _password(), "User-Agent": "siciet-ponte/1.0"}
    dati = None
    if corpo is not None:
        dati = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        intest["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(indirizzo() + percorso, data=dati, headers=intest), timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {"error": f"Errore del servizio esterno ({e.code})."}
    except OSError:
        return 502, {"error": "Servizio esterno non raggiungibile."}


def da_rimandare(db=None):
    """Voci di lettura cambiate rispetto all'ultimo invio: [(voce, impronta)]."""
    try:
        inviato = json.loads(INVIATO.read_text())
    except (FileNotFoundError, ValueError):
        inviato = {}
    out = []
    for v in A.leggi(db=db or A.DB):
        if v["tipo"] == "base" and v["chiave"] in RIMANDATE:
            h = hashlib.sha256(json.dumps(v["dati"], sort_keys=True).encode()).hexdigest()
            if inviato.get(v["chiave"]) != h:
                out.append((v, h))
    return out


def rimanda():
    """Invia fuori le letture cambiate (solo dopo il passaggio). Ritorna quante."""
    if not attivo():
        return 0
    cambiate = da_rimandare()
    if not cambiate:
        return 0
    codice, risposta = chiama("/dati", {"voci": [{k: v[k] for k in ("tipo", "chiave", "dati")} for v, _ in cambiate], "operatore": "Mac mini"})
    if codice != 200:
        raise RuntimeError(f"invio non riuscito: {codice} {risposta.get('error')}")
    try:
        inviato = json.loads(INVIATO.read_text())
    except (FileNotFoundError, ValueError):
        inviato = {}
    inviato.update({v["chiave"]: h for v, h in cambiate})
    INVIATO.write_text(json.dumps(inviato))
    return len(cambiate)
