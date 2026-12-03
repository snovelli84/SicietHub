"""Server web locale di SICIET Energia (solo libreria standard di Python), porta 8083.

La pagina è la stessa pubblicata (../energia/index.html), adattata al volo: dati presi da /api su questa macchina
e niente password (arriverà con gli accessi AD). L'originale non viene modificato."""
import argparse
import json
import re
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import archivio as A
import importa_mago as M
import ponte as P

PAGINA = Path(__file__).resolve().parent.parent / "energia"
QUI = Path(__file__).resolve().parent
DESIGN = QUI.parent / "design"
# collegamento ai costi Enel in testata e «Prendi da Mago» (Q8) nella scheda Carburanti: stesso caricatore, anteprima e conferma
DA_MAGO = r"""
// in testata: quando è stato letto Mago (lettura all'apertura della pagina, non scrive niente)
document.getElementById("agg").parentNode.insertAdjacentHTML("beforeend",'<br><small id="magoLetto">Lettura da Mago…</small>');
fetch("/api/mago/enel").then(async r=>{
  const j=await r.json();if(!r.ok)throw new Error(j.error);
  const n=j.proposte.length;
  document.getElementById("magoLetto").textContent="Dati Mago letti il "+new Date().toLocaleString("it-IT",{day:"2-digit",month:"2-digit",year:"numeric",hour:"2-digit",minute:"2-digit"})+" · "+(n?n+(n===1?" costo Enel da controllare":" costi Enel da controllare"):"nessun costo Enel da confermare");
}).catch(()=>{document.getElementById("magoLetto").textContent="Mago non raggiungibile"});
document.getElementById("btnExp").insertAdjacentHTML("beforebegin",'<a class="btn" href="/mago" style="text-decoration:none">Costi da Mago</a>');
const disegnaCarburanti=VIEWS.carb[1];
VIEWS.carb[1]=()=>{
  disegnaCarburanti();
  const t=document.querySelector("#cbForm .tools");if(!t)return;
  t.insertAdjacentHTML("beforeend",'<button type="button" class="btn" id="cbMago">Prendi i file Q8 da Mago</button>');
  document.getElementById("cbMago").onclick=async e=>{
    e.target.disabled=true;e.target.textContent="Lettura da Mago…";
    try{
      const r=await fetch("/api/mago/q8"),j=await r.json();
      if(!r.ok)throw new Error(j.error);
      if(!j.files.length)throw new Error("Nessun file Q8 trovato in Mago.");
      await leggiCarburanti(j.files.map(f=>new File([Uint8Array.from(atob(f.b64),c=>c.charCodeAt(0))],f.nome)));
    }catch(err){alert(err.message)}
    e.target.disabled=false;e.target.textContent="Prendi i file Q8 da Mago";
  };
};
"""
TIPI_FILE = {".png": "image/png", ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml"}
SOSTITUZIONI = (
    (r'\n  api:"[^"]*",', '\n  api:"/api",'),
    (r'if\(!ls\.get\(KP\)\|\|!operatore\(\)\)\{mostraAccesso\(\);return\}', 'if(!operatore()){mostraAccesso();return}'),
    (r'\n    <label class="f"><span>Password</span><input id="pwd"[^\n]*</label>', ''),
    (r'const n=document\.getElementById\("nome"\)\.value\.trim\(\),p=document\.getElementById\("pwd"\)\.value;\s*'
     r'if\(!n\|\|!p\)return;\s*ls\.set\(KN,n\);ls\.set\(KP,p\);document\.getElementById\("pwd"\)\.value="";',
     'const n=document.getElementById("nome").value.trim();\n  if(!n)return;\n  ls.set(KN,n);'),
    (r'Nome e password restano su questo dispositivo\.', 'Il nome resta su questo dispositivo.'),
    (r'const paginaLetture=\(\)=>new URL\("\.\./letture/",location\.href\)\.href;', 'const paginaLetture=()=>"https://hub.siciet.it/letture/";'),
)
# prima del passaggio le letture ricevute si guardano soltanto (accettarle qui le toglierebbe dalla pagina ancora in uso)
SOLO_LETTURA = ('invAccetta=invSalvaModifica=invEsito=async()=>alert("Il passaggio al Mac mini non è ancora fatto: '
                'accetta, modifica o rifiuta le letture dalla pagina di sempre, hub.siciet.it/energia");\n')


def pagina(html=None, passaggio=None):
    """La pagina pubblicata adattata all'uso locale; errore se un punto da adattare non si trova più."""
    html = html if html is not None else (PAGINA / "index.html").read_text(encoding="utf-8")
    for cerca, metti in SOSTITUZIONI:
        html, n = re.subn(cerca, lambda _: metti, html)
        if n != 1:
            raise RuntimeError(f"pagina cambiata, punto da adattare non trovato: {cerca[:50]}")
    aggiunte = DA_MAGO + ("" if (P.attivo() if passaggio is None else passaggio) else SOLO_LETTURA)
    html, n = re.subn(r"\navvia\(\);\n</script>", lambda _: "\n" + aggiunte + "avvia();\n</script>", html)
    if n != 1:
        raise RuntimeError("pagina cambiata: fine dello script non trovata")
    return vesti(html)


LOCKUP = ('<a class="lockup" href="./" aria-label="SICIET Energia"><img alt="" src="/design/logo/mark.png">'
          '<span class="rule" aria-hidden="true"></span><img class="scritta" alt="" src="/design/logo/energia.svg"></a>')
VESTE = ('<link rel="stylesheet" href="/design/siciet-adatta.css">\n'
         '<script>addEventListener("DOMContentLoaded",()=>{if(window.Chart&&innerWidth>=2200)Chart.defaults.font.size=15})</script>\n</head>')


def vesti(html):
    """Stile comune SICIET (design/siciet-adatta.css) e marchio degli altri servizi."""
    for cerca, metti in ((r'<a class="lockup" href="\./"[^\n]*?</a>', LOCKUP), (r"</head>", VESTE)):
        html, n = re.subn(cerca, lambda _: metti, html)
        if n != 1:
            raise RuntimeError(f"pagina cambiata, punto da adattare non trovato: {cerca[:50]}")
    return html


class Gestore(BaseHTTPRequestHandler):
    server_version = "SICIET-Energia/1.0"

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
                return self._invia(200, {"voci": A.leggi(int(da) if da.isdigit() else 0), "ora": ora})
            if u.path == "/api/invii":
                st = parse_qs(u.query).get("stato", ["nuova"])[0]
                return self._invia(*P.chiama("/invii?stato=" + (st if st in ("nuova", "accettata", "rifiutata") else "nuova")))
            if u.path == "/mago":
                return self._invia(200, (QUI / "web/mago.html").read_bytes(), "text/html; charset=utf-8")
            m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", u.path)
            if m and (DESIGN / m.group(1)).is_file():
                tipo = {"css": "text/css; charset=utf-8", "svg": "image/svg+xml", "png": "image/png"}[m.group(2)]
                return self._invia(200, (DESIGN / m.group(1)).read_bytes(), tipo)
            if u.path in ("/api/mago/enel", "/api/mago/q8"):
                try:
                    return self._invia(200, {"proposte": M.elenco()} if u.path.endswith("enel") else {"files": M.file_q8()})
                except Exception as e:                          # noqa: BLE001
                    print("ERRORE Mago", repr(e))
                    return self._invia(502, {"error": "Mago non risponde: riprova tra poco."})
            m = re.fullmatch(r"/(manifest\.webmanifest|icons/[\w\-]+\.png)", u.path)
            if m and (PAGINA / m.group(1)).is_file():
                f = PAGINA / m.group(1)
                return self._invia(200, f.read_bytes(), TIPI_FILE[f.suffix])
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", repr(e))
            return self._invia(500, {"error": "Errore del servizio (vedi log)."})

    def do_POST(self):
        percorso = urlparse(self.path).path
        if percorso not in ("/api/dati", "/api/invii/modifica", "/api/invii/esito", "/api/mago/enel"):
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
            if percorso == "/api/mago/enel":
                try:
                    M.decidi(d.get("numero"), d.get("azione"), d.get("operatore"), self.client_address[0])
                    return self._invia(200, {"ok": True})
                except ValueError as e:
                    return self._invia(400, {"error": str(e)})
                except Exception as e:                          # noqa: BLE001
                    print("ERRORE Mago", repr(e))
                    return self._invia(502, {"error": "Mago non risponde: riprova tra poco."})
            if percorso != "/api/dati":
                if not P.attivo():
                    return self._invia(409, {"error": "Passaggio non ancora fatto: usa la pagina di sempre."})
                try:
                    P.rimanda()                  # prima le letture già registrate, poi l'esito
                    return self._invia(*P.chiama(percorso[len("/api"):], d))
                except RuntimeError as e:
                    print("ERRORE", e)
                    return self._invia(502, {"error": "Servizio esterno non raggiungibile."})
            salvate, ora = A.salva(d.get("voci"), d.get("operatore"), self.client_address[0])
            return self._invia(200, {"ok": True, "salvate": salvate, "ora": ora})
        except (ValueError, json.JSONDecodeError) as e:
            return self._invia(400, {"error": str(e)})


def allineamento():
    """Ogni 5 minuti rimanda fuori le letture cambiate (non fa niente prima del passaggio)."""
    while True:
        try:
            n = P.rimanda()
            if n:
                print(f"{datetime.now().isoformat(timespec='seconds')} rimandate fuori {n} voci di lettura")
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE allineamento", repr(e))
        time.sleep(300)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8083)
    ap.add_argument("--indirizzo", default="0.0.0.0")
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.indirizzo, a.porta), Gestore)
    print(f"SICIET Energia su http://{a.indirizzo}:{a.porta}/")
    threading.Thread(target=allineamento, daemon=True).start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
