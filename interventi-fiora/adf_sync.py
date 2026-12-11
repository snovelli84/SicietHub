"""Sincronizzazione con il servizio dei rapporti dal campo (Cloudflare Worker «siciet-adf»).
Il Mac mini chiama il servizio, mai il contrario: porta su l'elenco degli ODL aperti e gli utenti, scarica i rapporti dei tecnici
con le foto, li importa nella scheda «Dal campo» e poi li fa cancellare dal servizio.
Configurazione: dati-locali/adf.json {"url": "https://…workers.dev"} e la chiave nel Portachiavi (voce «siciet-adf-chiave»), vedi tools/adf_config.py."""
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote

import archivio
import scadenze

STATO = {"ultima": None, "esito": "mai eseguita", "ok": None, "rapporti": 0, "richieste": 0, "errori": []}
AVVISO_RICHIESTE = None          # la imposta il server: manda la mail per le richieste dei clienti appena arrivate
_blocco = threading.Lock()


def configurazione():
    try:
        url = json.loads((archivio.DATI / "adf.json").read_text())["url"].rstrip("/")
    except (OSError, ValueError, KeyError):
        return None
    chiave = os.environ.get("SICIET_ADF_CHIAVE")
    if not chiave:
        r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "siciet-adf-chiave", "-w"], capture_output=True, text=True)
        chiave = r.stdout.strip() if r.returncode == 0 else ""
    return (url, chiave) if url.startswith("https://") and chiave else None


class Servizio:
    def __init__(self, url, chiave, apri=None):
        self.url, self.chiave, self.apri = url, chiave, apri or urllib.request.urlopen

    def chiama(self, metodo, percorso, corpo=None, grezzo=False):
        req = urllib.request.Request(self.url + percorso, method=metodo, headers={"X-Chiave": self.chiave, "Content-Type": "application/json", "User-Agent": "siciet-interventi/1.0"},
                                     data=None if corpo is None else json.dumps(corpo).encode())
        try:
            with self.apri(req, timeout=60) as r:
                dati = r.read()
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error", "")
            except ValueError:
                msg = ""
            raise RuntimeError(f"{metodo} {percorso}: {e.code} {msg}".strip())
        return dati if grezzo else json.loads(dati or b"{}")


def chiave_odl(o):
    return f"{o['commessa']}:{o['odl']}:{o['oda']}"


def _scad(o):
    s = scadenze.calcola(o)
    return dict(scadenza=s["scadenza"], livello=s["livello"]) if s else dict(scadenza="", livello="")


def odl_aperti(db=None):
    out = []
    for c in archivio.commesse(db):
        for o in archivio.elenco_campo(c["codice"], db):
            out.append(dict(chiave=chiave_odl(dict(o, commessa=c["codice"])), commessa=c["codice"], odl=o["odl"], oda=o["oda"], comune=o["comune"], impianto=o["impianto"],
                            intervento=o["intervento"], priorita=o["priorita"], stato=o["stato"], caposquadra=o["caposquadra"],
                            secondo_tecnico=o["secondo_tecnico"], entro=o["data_fine_esecuzione"], coordinate=o["coordinate"], misto=o["misto"],
                            **_scad(o)))
    return out


def _trova_odl(chiave, db=None):
    commessa, odl, oda = (chiave.split(":", 2) + ["", ""])[:3]
    with archivio._db(db) as c:
        r = c.execute("SELECT id FROM odl WHERE commessa=? AND odl=? AND oda=?", (commessa, odl, oda)).fetchone()
    return r[0] if r else None


def importa_rapporto(sv, r, db=None):
    """-> True se il rapporto è importato per intero (foto comprese) e si può far cancellare dal servizio."""
    with archivio._db(db) as c:
        gia = c.execute("SELECT rapporto_id FROM rapporti_adf WHERE uid=?", (r["uid"],)).fetchone()
    if gia:
        rid = gia[0]
    else:
        oid = _trova_odl(r["rapporto"].get("odl_chiave", ""), db)
        if oid is None:
            raise ValueError("l'intervento non esiste più")
        rid = archivio.nuovo_rapporto(oid, r["rapporto"], r["nome"] or r["login"], "adf:" + r["login"], db)
        with archivio._db(db) as c:
            c.execute("INSERT INTO rapporti_adf(uid, rapporto_id, importato_il) VALUES (?,?,?)", (r["uid"], rid, archivio._ora()))
    tutte = True
    for f in r.get("foto", []):
        with archivio._db(db) as c:
            if c.execute("SELECT 1 FROM foto_adf WHERE fid=?", (f["fid"],)).fetchone():
                continue
        try:
            dati = sv.chiama("GET", "/mac/foto/" + quote(f["fid"]), grezzo=True)
            archivio.foto_rapporto(rid, f["nome"], dati, r["nome"] or r["login"], db)
            with archivio._db(db) as c:
                c.execute("INSERT INTO foto_adf(fid) VALUES (?)", (f["fid"],))
        except (RuntimeError, ValueError) as e:
            tutte = False
            STATO["errori"].append(f"foto {f['nome']}: {e}")
    return tutte


def importa_richieste(sv, db=None):
    """Le richieste dei clienti (pagina esterna): ognuna diventa un ODL «Da confermare apertura». -> (uid da far cancellare, richieste nuove)."""
    fatte, nuove = [], []
    try:
        elenco = sv.chiama("GET", "/mac/richieste").get("richieste", [])
    except RuntimeError as e:
        if " 404" in str(e):                       # il servizio in rete non è ancora stato aggiornato con le richieste dei clienti
            return [], []
        raise
    for r in elenco:
        try:
            esito, o = archivio.richiesta_cliente(r["uid"], r["commessa"], r["richiesta"], r.get("ricevuto"), db)
        except ValueError as e:
            STATO["errori"].append(f"richiesta {r['uid'][:8]}: {e}")
            continue
        fatte.append(r["uid"])
        if esito != "già importata":
            nuove.append(dict(esito=esito, commessa=r["commessa"], richiesta=r["richiesta"], odl=o))
    STATO["richieste"] += len([n for n in nuove if n["esito"] == "creato"])
    return fatte, nuove


def sincronizza(sv=None, db=None):
    """Un giro: su elenco ODL e utenti, giù i rapporti. Non solleva errori: l'esito resta in STATO."""
    with _blocco:
        STATO["errori"] = []
        try:
            if sv is None:
                conf = configurazione()
                if not conf:
                    STATO.update(ultima=time.strftime("%Y-%m-%d %H:%M:%S"), esito="non configurata", ok=None)
                    return STATO
                sv = Servizio(*conf)
            sv.chiama("PUT", "/mac/utenti", {"utenti": archivio.utenti_per_cloud(db)})
            sv.chiama("PUT", "/mac/odl", {"commesse": [dict(codice=c["codice"], nome=c["nome"]) for c in archivio.commesse(db)], "odl": odl_aperti(db)})
            fatti = []
            for r in sv.chiama("GET", "/mac/rapporti")["rapporti"]:
                try:
                    if importa_rapporto(sv, r, db):
                        fatti.append(r["uid"])
                except ValueError as e:
                    STATO["errori"].append(f"rapporto di {r['nome']} del {r['rapporto'].get('data', '')}: {e}")
            if fatti:
                sv.chiama("POST", "/mac/ok", {"uids": fatti})
            fatte, nuove = importa_richieste(sv, db)
            if fatte:
                sv.chiama("POST", "/mac/richieste/ok", {"uids": fatte})
            if nuove and AVVISO_RICHIESTE:
                try:
                    AVVISO_RICHIESTE(nuove)
                except Exception as e:                   # noqa: BLE001 - la mail non deve fermare l'importazione
                    STATO["errori"].append(f"mail richieste: {e}")
            STATO.update(ok=not STATO["errori"], rapporti=STATO["rapporti"] + len(fatti), esito=f"{len(fatti)} rapporti importati, {len(fatte)} richieste clienti" + (f", {len(STATO['errori'])} problemi" if STATO["errori"] else ""))
        except Exception as e:                       # noqa: BLE001 - rete assente, servizio giù, chiave sbagliata…
            STATO.update(ok=False, esito=f"errore: {e}")
        STATO["ultima"] = time.strftime("%Y-%m-%d %H:%M:%S")
        return STATO


def avvia(intervallo=120):
    def giro():
        while True:
            if configurazione():
                sincronizza()
            time.sleep(intervallo)
    threading.Thread(target=giro, daemon=True, name="adf-sync").start()
