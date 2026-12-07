"""Server locale di SICIET PDR 125 (solo libreria standard), porta 8084.

Serve la pagina pubblicata (../pdr/index.html) adattata al volo: dati condivisi in data/pdr.db su questa macchina
e niente password (arriverà con gli accessi AD). L'archivio è lo stesso modulo di SICIET Energia."""
import argparse
import importlib.util
import json
import re
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse, unquote

QUI = Path(__file__).resolve().parent
DESIGN = QUI.parent / "design"
PAGINA = QUI.parent / "pdr"
DB = QUI / "data" / "pdr.db"
_s = importlib.util.spec_from_file_location("archivio_pdr", QUI.parent / "energia-locale" / "archivio.py")
A = importlib.util.module_from_spec(_s)          # copia propria del modulo: i suoi TIPI non toccano Energia
_s.loader.exec_module(A)
A.TIPI = ("ind", "imp", "evt", "org")

DAL_DOMINIO = '{const HUB_NOME=decodeURIComponent((document.cookie.match(/(?:^|; )hub_nome=([^;]*)/)||[])[1]||"");if(HUB_NOME)ls.set(KN,HUB_NOME)}\n'
TIPI_FILE = {".js": "text/javascript; charset=utf-8", ".png": "image/png", ".webmanifest": "application/manifest+json"}
SOSTITUZIONI = (
    (r'\n  api:"",', '\n  api:"/api",'),
    (r'\n    <label for="pwd">Password</label>\n    <input id="pwd"[^\n]*', ''),
    (r'if\(!ls\.get\(KP\)\|\|!operatore\(\)\)\{mostraAccesso\(\);return\}', 'if(!operatore()){mostraAccesso();return}'),
    (r'const n=\$\("nome"\)\.value\.trim\(\),p=\$\("pwd"\)\.value;', 'const n=$("nome").value.trim();'),
    (r'if\(!n\|\|!p\)\{(\$\("loginErr"\)\.hidden=false;\$\("loginErr"\)\.textContent=)"Inserisci nome e password\.";return\}',
     r'if(!n){\1"Inserisci il tuo nome.";return}'),
    (r'ls\.set\(KN,n\);ls\.set\(KP,p\);\$\("pwd"\)\.value="";avvia\(\);', 'ls.set(KN,n);avvia();'),
    (r'\n\$\("pwd"\)\.addEventListener\([^\n]*', '\n$("nome").addEventListener("keydown",e=>{if(e.key==="Enter")$("btnLogin").click()});'),
)


def pagina(html=None):
    """La pagina pubblicata adattata all'uso locale; errore se un punto da adattare non si trova più."""
    html = html if html is not None else (PAGINA / "index.html").read_text(encoding="utf-8")
    for cerca, metti in SOSTITUZIONI:
        html, n = re.subn(cerca, metti if "\\1" in metti else (lambda _, m=metti: m), html)
        if n != 1:
            raise RuntimeError(f"pagina cambiata, punto da adattare non trovato: {cerca[:50]}")
    for cerca, metti in ((r'<span class="logo"><img[^\n]*?</span>', LOCKUP), (r"</head>", VESTE),
                         (r"<h1>PDR 125 – Parità di genere<small>", "<h1><small>Parità di genere · ")):
        html, n = re.subn(cerca, lambda _: metti, html)
        if n != 1:
            raise RuntimeError(f"pagina cambiata, punto da adattare non trovato: {cerca[:50]}")
    html, n = re.subn(r"\navvia\(\);\n", lambda _: "\n" + DAL_DOMINIO + "avvia();\n", html)
    if n != 1:
        raise RuntimeError("pagina cambiata: avvio non trovato")
    return html


LOCKUP = ('<span class="lockup" role="img" aria-label="SICIET PDR 125"><img alt="" src="/design/logo/mark.png">'
          '<span class="rule" aria-hidden="true"></span><img class="scritta" alt="" src="/design/logo/pdr.svg"></span>')
VESTE = '<link rel="stylesheet" href="/design/siciet-adatta.css">\n</head>'


def chi_hub(richiesta):
    """Il nome passato dall'HUB; vale solo se la richiesta arriva dal Mac mini stesso."""
    n = richiesta.headers.get("X-Hub-Utente")
    return unquote(n)[:60] if n and richiesta.client_address[0] == "127.0.0.1" else ""


class Gestore(BaseHTTPRequestHandler):
    server_version = "SICIET-PDR/1.0"

    def log_message(self, fmt, *args):
        print(f"{datetime.now().isoformat(timespec='seconds')} {self.client_address[0]} {fmt % args}")

    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8"):
        dati = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(dati)

    def do_GET(self):
        u = urlparse(self.path)
        try:
            if u.path in ("/", "/index.html"):
                return self._invia(200, pagina().encode("utf-8"), "text/html; charset=utf-8")
            if u.path == "/api/ping":
                return self._invia(200, {"ok": True})
            if u.path == "/api/dati":
                da = parse_qs(u.query).get("da", ["0"])[0]
                ora = int(datetime.now().timestamp() * 1000)
                return self._invia(200, {"voci": A.leggi(int(da) if da.isdigit() else 0, DB), "ora": ora})
            m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", u.path)
            if m and (DESIGN / m.group(1)).is_file():
                tipo = {"css": "text/css; charset=utf-8", "svg": "image/svg+xml", "png": "image/png"}[m.group(2)]
                return self._invia(200, (DESIGN / m.group(1)).read_bytes(), tipo)
            m = re.fullmatch(r"/(indicatori\.js|manifest\.webmanifest|icons/[\w\-]+\.png)", u.path)
            if m and (PAGINA / m.group(1)).is_file():
                f = PAGINA / m.group(1)
                return self._invia(200, f.read_bytes(), TIPI_FILE[f.suffix])
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", repr(e))
            return self._invia(500, {"error": "Errore del servizio (vedi log)."})

    def do_POST(self):
        if urlparse(self.path).path != "/api/dati":
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        # solo JSON: così un sito esterno aperto nel browser di un collega non può scrivere qui
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._invia(415, {"error": "Dati non validi."})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 8 * 1024 * 1024:
                return self._invia(413, {"error": "Richiesta vuota o troppo grande."})
            d = json.loads(self.rfile.read(n).decode("utf-8"))
            if not isinstance(d, dict):
                raise ValueError("Dati non validi.")
            salvate, ora = A.salva(d.get("voci"), chi_hub(self) or d.get("operatore"), self.client_address[0], DB)
            return self._invia(200, {"ok": True, "salvate": salvate, "ora": ora})
        except (ValueError, json.JSONDecodeError) as e:
            return self._invia(400, {"error": str(e)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8084)
    ap.add_argument("--indirizzo", default="0.0.0.0")
    a = ap.parse_args()
    print(f"SICIET PDR 125 su http://{a.indirizzo}:{a.porta}/")
    ThreadingHTTPServer((a.indirizzo, a.porta), Gestore).serve_forever()


if __name__ == "__main__":
    main()
