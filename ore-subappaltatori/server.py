"""SICIET Ore subappaltatori (porta 8092): le ore dei dipendenti dei subappaltatori per commessa e variante, dalle quali nasce l'ordine.
Pagine: /   API: GET /api/commesse | /api/scheda?commessa=&mese= | /api/mail?id= | /api/pagamenti?piva=&mese=
POST (JSON): /api/ore /api/persona /api/persona-togli /api/tariffa /api/fornitore /api/variante /api/conferma /api/riapri /api/importa
Conferma = il capo commessa blocca le ore e parte la mail all'ufficio acquisti (spenta finché «invio_mail» non è true in config)."""
import base64
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from ore import db, importa, mail

WEB = Path(__file__).resolve().parent / "web"
DESIGN = Path(__file__).resolve().parent.parent / "design"
TIPI = {".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}


class H(BaseHTTPRequestHandler):
    def _out(self, codice, corpo, tipo="application/json; charset=utf-8"):
        b = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _hub(self):
        n = self.headers.get("X-Hub-Utente")
        return unquote(n)[:60] if n and self.client_address[0] == "127.0.0.1" else ""

    def _chi(self, d=None):
        return self._hub() or str((d or {}).get("identita") or "Capo commessa")[:60]

    def _consenti(self, commessa):
        """Chi entra dall'HUB come capo commessa (Solo-Mie) vede e tocca solo le commesse di cui è capo."""
        if self.headers.get("X-Hub-Solo-Mie") == "1" and self.client_address[0] == "127.0.0.1":
            if commessa not in db.commesse_di(self._hub()):
                raise PermissionError("non sei il capo di questa commessa")

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/":
                return self._out(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
            m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", u.path)
            if m and (DESIGN / m.group(1)).is_file():
                return self._out(200, (DESIGN / m.group(1)).read_bytes(), TIPI["." + m.group(2)])
            if u.path == "/api/hub/da-fare":                       # voci «Da fare» per l'Area riservata
                mie = db.commesse_di(self._hub()) if self._hub() else []
                voci = [dict(id=f"conferma-{com}-{m}", urgenza="media", titolo=f"Conferma le ore di {db.MESI_IT[int(m[5:]) - 1]} · {com}",
                             dettaglio="Servono per l'ordine agli acquisti · SICIET Ore subappaltatori") for com, m in db.da_confermare(mie)]
                return self._out(200, dict(voci=voci))
            if u.path == "/api/commesse":
                solo = self.headers.get("X-Hub-Solo-Mie") == "1" and self.client_address[0] == "127.0.0.1"
                return self._out(200, dict(commesse=db.commesse_di(self._hub()) if solo else db.CFG["commesse"], acquisti=db.CFG["acquisti"], invio_mail=db.CFG["invio_mail"]))
            if u.path == "/api/scheda":
                self._consenti(q["commessa"])
                return self._out(200, db.scheda(q["commessa"], q["mese"]))
            if u.path == "/api/mail":
                with db.conn() as c:
                    r = c.execute("SELECT * FROM mail WHERE id=?", (int(q["id"]),)).fetchone()
                if r:
                    self._consenti(r["commessa"])
                return self._out(200, dict(r) if r else {})
            if u.path == "/api/pagamenti":
                if self.headers.get("X-Hub-Solo-Mie") == "1":
                    raise PermissionError("riservato ad Amministrazione e Direzione")
                return self._out(200, db.per_pagamenti(re.sub(r"\W", "", q.get("piva", "")).upper(), q.get("mese")))
            return self._out(404, {"errore": "pagina non trovata"})
        except PermissionError as e:
            return self._out(403, {"errore": str(e)})
        except (ValueError, KeyError) as e:
            return self._out(400, {"errore": str(e)})

    def do_POST(self):
        p = urlparse(self.path).path
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= 8 * 1024 * 1024:
                raise ValueError("richiesta troppo grande")
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self._out(415, {"errore": "dati non validi"})
            d = json.loads(self.rfile.read(n) or b"{}")
            chi, com, mese = self._chi(d), str(d.get("commessa") or ""), str(d.get("mese") or "")
            self._consenti(com)
            if mese and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mese):
                raise ValueError("mese non valido")
            if p == "/api/ore":
                db.imposta_ore(com, mese, int(d["persona_id"]), str(d["variante"]), d.get("ore"), chi)
            elif p == "/api/ore-giorno":
                db.imposta_ore_giorno(com, str(d.get("giorno") or ""), int(d["persona_id"]), str(d["variante"]), d.get("ore"), chi)
            elif p == "/api/persona":
                db.aggiungi_persona(int(d["fornitore_id"]), str(d.get("cognome", "")), str(d.get("nome", "")), str(d.get("qualifica", "")), com, chi)
            elif p == "/api/persona-togli":
                db.togli_persona(int(d["persona_id"]), com, chi)
            elif p == "/api/tariffa":
                db.imposta_tariffa(com, int(d["fornitore_id"]), d["tariffa"], chi)
            elif p == "/api/fornitore":
                db.nuovo_fornitore(com, str(d.get("nome", "")), d.get("piva"), d.get("mago"), d.get("tariffa"), chi)
            elif p == "/api/variante":
                db.aggiungi_variante(com, str(d.get("codice", "")), d.get("cliente"), chi)
            elif p == "/api/importa":
                return self._out(200, importa.importa(base64.b64decode(d.get("xls") or "", validate=True), com, mese, chi))
            elif p == "/api/conferma":
                db.verifica_commessa(com)
                with db.BLOCCO, db.conn() as c:
                    db._aperto(c, com, mese)
                    s = db.scheda(com, mese)
                    attivi = [f for f in s["fornitori"] if f["ore_totali"] > 0]
                    if not attivi:
                        raise ValueError("non ci sono ore da confermare")
                    q = db.ora()
                    c.execute("INSERT OR REPLACE INTO mesi VALUES (?,?,?,?,?)", (com, mese, "confermato", chi, q))
                    esiti = [mail.invia_o_registra(c, com, mese, f, s["varianti"], chi, q) for f in attivi]
                    db.log(c, chi, "conferma", com, mese, "; ".join(f"{f['nome']} {f['importo']}" for f in attivi))
                return self._out(200, dict(ok=True, mail=esiti))
            elif p == "/api/riapri":
                motivo = str(d.get("motivo") or "").strip()
                if not motivo:
                    raise ValueError("scrivi il motivo della riapertura")
                db.verifica_commessa(com)
                with db.BLOCCO, db.conn() as c:
                    c.execute("INSERT OR REPLACE INTO mesi VALUES (?,?,?,?,?)", (com, mese, "aperto", chi, db.ora()))
                    db.log(c, chi, "riapri", com, mese, motivo)
            else:
                return self._out(404, {"errore": "pagina non trovata"})
            return self._out(200, {"ok": True})
        except PermissionError as e:
            return self._out(403, {"errore": str(e)})
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
            return self._out(400, {"errore": str(e)})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    db.conn().close()
    ThreadingHTTPServer(("127.0.0.1", db.CFG["porta"]), H).serve_forever()
