"""Prototipo LISL. Solo Mac mini e PC di Simone. Non tocca l'app Spedizioni."""
import json
import mimetypes
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import lisl
import spedisci as S

QUI = Path(__file__).resolve().parent
DB = QUI / "dati-locali" / "lisl.db"
DESIGN = QUI.parent / "design"
PORTA = 8088
NOTI = QUI / "dati-locali" / "container-noti.json"
AMMESSI = {"127.0.0.1", "10.10.60.14", "10.10.60.2"}
NOMI_HOST = {f"{h}:{PORTA}" for h in ("127.0.0.1", "localhost", "10.10.60.14")}


def apri():
    c = sqlite3.connect(DB, timeout=10)
    c.execute("create table if not exists lisl(id integer primary key, dati text, modificato text, eliminato text)")
    c.execute("create table if not exists conf(chiave text primary key, valore text)")
    c.execute("create table if not exists sped(commessa text primary key, dati text, versione int)")
    return c


def spedizione(c, commessa):
    r = c.execute("select dati,versione from sped where commessa=?", (commessa,)).fetchone()
    if r:
        return json.loads(r[0]), r[1]
    if commessa == "DEMO":
        noti = json.loads(NOTI.read_text()) if NOTI.is_file() else []
        return S.demo(S.voci("DEMO"), noti, S.cliente_mago("S2040")), 0
    return {"commessa": commessa, "cliente": S.cliente_mago(commessa), "prova": False, "ordini": [], "pallet": [], "container": []}, 0


def configurazione(c):
    r = c.execute("select valore from conf where chiave='conf'").fetchone()
    return json.loads(r[0]) if r else {"fornitori": [], "destinazioni": []}


class H(BaseHTTPRequestHandler):
    def invia(self, corpo, tipo="application/json; charset=utf-8", stato=200):
        if not isinstance(corpo, bytes):
            corpo = json.dumps(corpo).encode()
        self.send_response(stato)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def permesso(self):
        if self.client_address[0] in AMMESSI and self.headers.get("Host") in NOMI_HOST:
            return True
        self.invia({"errore": "non autorizzato"}, stato=403)
        return False

    def do_GET(self):
        if not self.permesso():
            return
        p = urlparse(self.path).path
        if p == "/":
            return self.invia((QUI / "index.html").read_bytes(), "text/html; charset=utf-8")
        if p.startswith("/design/"):
            f = (DESIGN / p[8:]).resolve()
            if f.is_file() and DESIGN.resolve() in f.parents:
                return self.invia(f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        if p == "/spedizione":
            return self.invia((QUI / "spedizione.html").read_bytes(), "text/html; charset=utf-8")
        if p in ("/api/spedizione", "/content-list", "/packing-list"):
            commessa = q.get("commessa", "S2040")
            if not commessa.isalnum():
                return self.invia({"errore": "commessa"}, stato=400)
            pezzi = S.voci(commessa)
            with apri() as c:
                dati, versione = spedizione(c, commessa)
            if p == "/api/spedizione":
                return self.invia({"stato": dati, "versione": versione, "pezzi": list(pezzi.values()), "imballi": lisl.IMBALLI,
                                   "noti": json.loads(NOTI.read_text()) if NOTI.is_file() else []})
            try:
                stampa = S.content_list if p == "/content-list" else S.packing_list
                return self.invia(stampa(dati, q.get("id"), pezzi).encode(), "text/html; charset=utf-8")
            except (StopIteration, KeyError):
                return self.invia({"errore": "non trovato"}, stato=404)
        with apri() as c:
            if p == "/api/tutto":
                elenco = [dict(json.loads(d), id=i, modificato=m) for i, d, m in c.execute(
                    "select id,dati,modificato from lisl where eliminato is null order by id desc")]
                return self.invia({"lisl": elenco, "conf": configurazione(c), "imballi": lisl.IMBALLI})
        self.invia({"errore": "non trovato"}, stato=404)

    def do_POST(self):
        if not self.permesso():
            return
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.invia({"errore": "richiesta non valida"}, stato=415)
        n = int(self.headers.get("Content-Length", 0))
        if not 0 < n <= 3_000_000:
            return self.invia({"errore": "dimensione non valida"}, stato=413)
        d = json.loads(self.rfile.read(n))
        p = urlparse(self.path).path
        ora = time.strftime("%Y-%m-%d %H:%M:%S")
        if p == "/api/controlla":
            righe, problemi = lisl.controlla(d["testata"], d["righe"])
            return self.invia({"righe": righe, "problemi": problemi})
        if p in ("/api/spedizione", "/api/lisl-da"):
            commessa = str(d.get("commessa", ""))
            if not commessa.isalnum():
                return self.invia({"errore": "commessa"}, stato=400)
            pezzi = S.voci(commessa)
            with apri() as c:
                c.execute("begin immediate")
                vecchio, versione = spedizione(c, commessa)
                if p == "/api/lisl-da":
                    bozza = json.dumps(S.lisl_da(vecchio, d["ordine"], pezzi), ensure_ascii=False)
                    return self.invia({"id": c.execute("insert into lisl(dati,modificato) values(?,?)", (bozza, ora)).lastrowid})
                if d.get("versione") != versione:
                    return self.invia({"errore": "I dati sono cambiati in un'altra finestra: ricarica la pagina."}, stato=409)
                try:
                    nuovo = S.salva(vecchio, d["stato"], pezzi)
                except ValueError as x:
                    return self.invia({"errore": str(x)}, stato=400)
                c.execute("insert or replace into sped values(?,?,?)", (commessa, json.dumps(nuovo, ensure_ascii=False), versione + 1))
                return self.invia({"stato": nuovo, "versione": versione + 1})
        with apri() as c:
            if p == "/api/salva":
                dati = json.dumps({"testata": d["testata"], "righe": d["righe"]}, ensure_ascii=False)
                if d.get("id"):
                    c.execute("update lisl set dati=?, modificato=? where id=?", (dati, ora, d["id"]))
                    return self.invia({"id": d["id"]})
                return self.invia({"id": c.execute("insert into lisl(dati,modificato) values(?,?)", (dati, ora)).lastrowid})
            if p == "/api/elimina":
                c.execute("update lisl set eliminato=? where id=?", (ora, d["id"]))
                return self.invia({})
            if p == "/api/conf":
                c.execute("insert or replace into conf values('conf',?)", (json.dumps(d, ensure_ascii=False),))
                return self.invia({})
        self.invia({"errore": "non trovato"}, stato=404)


if __name__ == "__main__":
    print(f"Prototipo LISL su http://0.0.0.0:{PORTA}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORTA), H).serve_forever()
