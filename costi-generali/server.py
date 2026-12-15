"""SICIET Costi Generali (porta 8093, solo 127.0.0.1): i costi generali di SICIET letti da Mago in tempo reale (conti con nota GENERALE),
anno in corso contro l'anno precedente, con altri anni a scelta. Solo Direzione e Amministrazione (il controllo è dell'HUB).
GET: / | /api/dati?anni=2026,2025&periodo=stesso|intero&imposte=1&forza=1 | /api/movimenti?conto=&anno= | /api/volume   POST: /api/volume"""
import json
import re
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from costi import dati, mago, volume

WEB = Path(__file__).resolve().parent / "web"
DESIGN = Path(__file__).resolve().parent.parent / "design"
TIPI = {".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}


def _mmgg(x):
    """«03-25» -> 325 (mese*100+giorno), 0 se non valido."""
    m = re.fullmatch(r"(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", x or "")
    return int(m[1]) * 100 + int(m[2]) if m else 0


class H(BaseHTTPRequestHandler):
    def _out(self, codice, corpo, tipo="application/json; charset=utf-8"):
        b = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(b)

    def _chi(self):
        n = self.headers.get("X-Hub-Utente")
        return unquote(n)[:60] if n and self.client_address[0] == "127.0.0.1" else "Mac mini"

    def _vietato(self):
        """I capi commessa (X-Hub-Solo-Mie) non entrano: questa pagina è per Direzione e Amministrazione."""
        return self.headers.get("X-Hub-Solo-Mie") == "1" and self.client_address[0] == "127.0.0.1"

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", u.path)
            if m and (DESIGN / m.group(1)).is_file():
                return self._out(200, (DESIGN / m.group(1)).read_bytes(), TIPI["." + m.group(2)])
            if self._vietato():
                return self._out(403, {"errore": "riservato a Direzione e Amministrazione"})
            if u.path == "/":
                return self._out(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/dati":
                oggi = date.today()
                periodo = q.get("periodo") if q.get("periodo") in ("default", "intero", "stesso", "custom") else "default"
                dal = al = None
                if periodo == "custom":
                    dal, al = _mmgg(q.get("dal", "")), _mmgg(q.get("al", ""))
                    if not dal or not al or dal > al:
                        raise ValueError("periodo non valido: «dal» deve venire prima di «al»")
                letto, quando = mago.letto(oggi, bool(q.get("forza")), dal or 101, al or 1231)
                disp = dati.anni_disponibili(letto)
                anni = [int(a) for a in re.findall(r"\d{4}", q.get("anni", "")) if int(a) in disp][:8] or [a for a in (oggi.year, oggi.year - 1) if a in disp]
                vol = volume.tutti()
                r = dati.costruisci(letto, anni, periodo, q.get("imposte", "1") != "0", vol, oggi)
                return self._out(200, dict(r, oggi=oggi.isoformat(), aggiornato=__import__("time").strftime("%H:%M:%S", __import__("time").localtime(quando)),
                                           anni=anni, disponibili=disp, chiusi=letto["chiusi"], periodo=periodo, dal=q.get("dal"), al=q.get("al"),
                                           con_imposte=q.get("imposte", "1") != "0", volume={a: vol.get(a) for a in disp}, n_conti=len(letto["conti"])))
            if u.path == "/api/movimenti":
                if not re.fullmatch(r"06\d{6}", q.get("conto", "")) or not re.fullmatch(r"\d{4}", q.get("anno", "")):
                    raise ValueError("conto o anno non validi")
                letto, _ = mago.letto(date.today())
                if q["conto"] not in letto["conti"]:
                    raise ValueError("il conto non è tra i costi generali")
                mov = mago.movimenti(q["conto"], q["anno"])
                return self._out(200, dict(conto=q["conto"], descrizione=letto["conti"][q["conto"]][0], anno=int(q["anno"]), movimenti=mov,
                                           totale=round(sum(x["importo"] for x in mov), 2), troncato=len(mov) >= 3000))
            if u.path == "/api/volume":
                return self._out(200, {str(a): v for a, v in sorted(volume.tutti().items())})
            return self._out(404, {"errore": "pagina non trovata"})
        except (ValueError, KeyError) as e:
            return self._out(400, {"errore": str(e)})
        except Exception as e:                                    # Mago non raggiungibile, ecc.
            print("ERRORE", type(e).__name__, e, flush=True)
            return self._out(503, {"errore": "Non riesco a leggere Mago: riprova tra poco."})

    def do_POST(self):
        if urlparse(self.path).path != "/api/volume":
            return self._out(404, {"errore": "pagina non trovata"})
        try:
            if self._vietato():
                return self._out(403, {"errore": "riservato a Direzione e Amministrazione"})
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 10000 or not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self._out(400, {"errore": "dati non validi"})
            d = json.loads(self.rfile.read(n))
            volume.imposta(d["anno"], d["valore"], d.get("nota"), self._chi())
            return self._out(200, {"ok": True})
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
            return self._out(400, {"errore": str(e)})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", mago.CFG["porta"]), H).serve_forever()
