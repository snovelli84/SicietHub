"""SICIET POS (porta 8094, solo 127.0.0.1): aiuta a redigere il Piano Operativo di Sicurezza di una commessa.
Dati della commessa e offerta da Apertura Commessa (sola lettura), persone/visite/abilitazioni da Quartaevo (sola lettura), libreria delle fasi e dei rischi.
Pagine: /   API: GET /api/commesse | /api/commessa?c= | /api/offerta?c=&id= | /api/libreria | /api/mezzi | /api/lavoratori | /api/io   PUT /api/pos
Accesso: chi è in config «utenti» (login) o è amministratore dell'HUB; senza HUB solo dal Mac mini."""
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from pos import archivi, clienti, commesse, db, modello, persone, word
from pos import corpo as corpo_mod

QUI = Path(__file__).resolve().parent
WEB, DESIGN, DATI = QUI / "web", QUI.parent / "design", QUI / "dati"
TIPI = {".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}
COD = re.compile(r"S\d{4}[A-Z]{0,4}\d{0,3}")


class H(BaseHTTPRequestHandler):
    def log_message(self, f, *a):
        print(self.log_date_time_string(), self.client_address[0], f % a, flush=True)

    def _out(self, codice, corpo, tipo="application/json; charset=utf-8", nome=None, disposizione="inline"):
        b = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if nome:
            self.send_header("Content-Disposition", f'{disposizione}; filename="{nome}"')
        self.end_headers()
        self.wfile.write(b)

    def _io(self):
        """-> (chi, ammesso). Dall'HUB: nome e login passati nelle intestazioni (valgono solo da 127.0.0.1)."""
        loc = self.client_address[0] == "127.0.0.1"
        nome = unquote(self.headers.get("X-Hub-Utente") or "")[:60] if loc else ""
        login = (self.headers.get("X-Hub-Login") or "").strip().lower() if loc else ""
        admin = loc and self.headers.get("X-Hub-Admin") == "1"
        if not loc:
            return "", False
        if not login and not nome:
            return "Mac mini", True
        return nome or login, admin or login in {u.lower() for u in db.CFG["utenti"]}

    def _gate(self):
        chi, ok = self._io()
        if not ok:
            self._out(403, {"error": "SICIET POS: accesso non abilitato per te."})
            return None
        return chi

    def do_GET(self):
        u = urlparse(self.path)
        p, q = u.path, {k: v[0] for k, v in parse_qs(u.query).items()}
        m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", p)
        if m and (DESIGN / m.group(1)).is_file():
            return self._out(200, (DESIGN / m.group(1)).read_bytes(), TIPI["." + m.group(2)])
        chi = self._gate()
        if chi is None:
            return
        try:
            if p == "/":
                return self._out(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
            if p == "/api/io":
                return self._out(200, dict(chi=chi, azienda=db.CFG["azienda"]))
            if p == "/api/commesse":
                return self._out(200, dict(commesse=commesse.elenco(), pos=db.elenco()))
            if p == "/api/commessa":
                c = q.get("c", "")
                s = COD.fullmatch(c) and commesse.scheda(c)
                if not s:
                    return self._out(404, {"error": "Commessa non trovata."})
                esistente = db.leggi(c)
                if esistente:
                    esistente["dati"] = modello.migra(esistente["dati"])
                return self._out(200, dict(scheda=s, pos=esistente or dict(commessa=c, dati=modello.nuovo(s, chi), rev=0, stato="nuovo")))
            if p == "/api/offerta":
                r = commesse.file_allegato(q.get("c", ""), int(q.get("id", "0")))
                if r is None:
                    return self._out(404, {"error": "File non trovato."})
                nome = re.sub(r"[^\w.\- ]", "_", r[1])
                return self._out(200, r[0].read_bytes(), "application/pdf" if nome.lower().endswith(".pdf") else "application/octet-stream", nome)
            if p == "/api/libreria":
                return self._out(200, archivi.leggi("libreria.json"))
            if p == "/api/word":                            # documenti Word generati dal POS salvato: ?c=S2060&doc=1|2|3
                c = q.get("c", "")
                esistente = db.leggi(c) if COD.fullmatch(c) else None
                if not esistente:
                    return self._out(404, {"error": "Salva prima il POS."})
                dati = modello.migra(esistente["dati"])
                lav = modello.arricchisci(dati)
                doc = q.get("doc", "")
                if doc == "0":
                    corpo, avvisi = (corpo_mod.corpo_b if dati.get("modello_corpo") == "cliente" else corpo_mod.corpo_a)(dati, lav)
                    nome = "POS corpo"
                    print("corpo POS:", avvisi, flush=True)
                elif doc == "1":
                    corpo, nome = word.allegato1(dati, lav), "Allegato 1 - Organigramma"
                elif doc == "2":
                    corpo, nome = word.allegato2(dati, lav), "Allegato 2 - Lavoratori"
                elif doc == "3":
                    corpo, nome = word.allegato3(dati, None, None), "Allegato 3 - Attrezzature e macchine"
                else:
                    return self._out(400, {"error": "Documento sconosciuto."})
                db.registra(chi, "scarica Word", c, nome)
                titolo = re.sub(r"[^\w.\- ]", "_", f"{nome} {c} rev {esistente['rev']}")
                return self._out(200, corpo, "application/vnd.openxmlformats-officedocument.wordprocessingml.document", titolo + ".docx", "attachment")
            if p == "/api/organigramma":                    # anteprima dell'immagine dell'organigramma
                c = q.get("c", "")
                esistente = db.leggi(c) if COD.fullmatch(c) else None
                if not esistente:
                    return self._out(404, {"error": "Salva prima il POS."})
                dati = modello.migra(esistente["dati"])
                png, _ = word.organigramma_png(word.organigramma(dati, modello.arricchisci(dati)))
                return self._out(200, png, "image/png")
            if p == "/api/profili-sito":
                return self._out(200, archivi.leggi("profili_sito.json"))
            if p == "/api/squadre":
                return self._out(200, archivi.squadre())
            if p == "/api/clienti":                         # anagrafica clienti di Mago, per committente e impresa appaltatrice
                return self._out(200, clienti.cerca(q.get("q", "")))
            if p == "/api/mezzi":
                return self._out(200, json.loads((DATI / "mezzi_attrezzature.json").read_text(encoding="utf-8")))
            if p == "/api/persone":
                return self._out(200, persone.tutti())
            if p == "/api/lavoratori":                      # dati di Quartaevo dei lavoratori del POS (visite: registrato chi li apre)
                c = q.get("c", "")
                esistente = db.leggi(c) if COD.fullmatch(c) else None
                if not esistente:
                    return self._out(404, {"error": "Salva prima il POS."})
                esistente["dati"] = modello.migra(esistente["dati"])
                lav = modello.arricchisci(esistente["dati"])
                db.registra(chi, "legge visite e abilitazioni", c, f"{len(lav)} lavoratori")
                return self._out(200, dict(lavoratori=lav, controlli=modello.controlli(esistente["dati"], lav)))
            return self._out(404, {"error": "Richiesta sconosciuta."})
        except (ValueError, KeyError) as e:
            return self._out(400, {"error": str(e) or "Dati non validi."})
        except Exception as e:                              # noqa: BLE001
            print("ERRORE", type(e).__name__, e, flush=True)
            return self._out(502, {"error": "Errore (Quartaevo o Mago non rispondono?): riprova tra poco."})

    def do_DELETE(self):
        u = urlparse(self.path)
        chi = self._gate()
        if chi is None:
            return
        if u.path != "/api/squadra":
            return self._out(404, {"error": "Richiesta sconosciuta."})
        i = (parse_qs(u.query).get("id") or [""])[0]
        archivi.elimina_squadra(i)
        db.registra(chi, "elimina squadra", "", i)
        return self._out(200, {"ok": True})

    def do_PUT(self):
        p = urlparse(self.path).path
        chi = self._gate()
        if chi is None:
            return
        if p not in ("/api/pos", "/api/squadra") or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._out(404, {"error": "Richiesta sconosciuta."})
        if p == "/api/squadra":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                d = json.loads(self.rfile.read(n).decode("utf-8")) if 0 < n <= 100000 else {}
                s = archivi.salva_squadra(d.get("nome"), d.get("persone") or [], d.get("id"))
                db.registra(chi, "salva squadra", "", s["nome"])
                return self._out(200, s)
            except ValueError as e:
                return self._out(400, {"error": str(e)})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 2 * 1024 * 1024:
                return self._out(413, {"error": "Dati troppo grandi."})
            d = json.loads(self.rfile.read(n).decode("utf-8"))
            c = str(d.get("commessa", ""))
            if not COD.fullmatch(c) or commesse.scheda(c) is None or not isinstance(d.get("dati"), dict):
                raise ValueError("Dati non validi.")
            return self._out(200, {"rev": db.salva(c, d["dati"], int(d.get("rev") or 0), chi)})
        except ValueError as e:
            return self._out(409 if "modificato" in str(e) else 400, {"error": str(e)})
        except Exception as e:                              # noqa: BLE001
            print("ERRORE", type(e).__name__, e, flush=True)
            return self._out(500, {"error": "Errore del servizio (vedi log)."})


if __name__ == "__main__":
    print(f"SICIET POS su http://127.0.0.1:{db.CFG['porta']}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", db.CFG["porta"]), H).serve_forever()
