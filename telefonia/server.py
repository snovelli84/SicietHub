"""SICIET Telefonia: server web locale (solo libreria standard + pypdf/openpyxl), porta 8091.

Solo Direzione e Amministrazione (intestazioni X-Hub-* del HUB; senza HUB, in prova, chi apre l'app)."""
import argparse
import json
import re
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from telefonia import archivio as A

QUI = Path(__file__).resolve().parent
GRUPPI_OK = {"R_Direzione", "R_Amministrazione"}
COMPLETI = {"simone.novelli"}                       # chi può passare dalla vista Direzione alla vista «tutto» (login HUB)


def autorizzato(h, indirizzo):
    if h.get("X-Hub-Utente") is None:
        return True                                  # senza HUB: solo in prova (il servizio ascolta solo su 127.0.0.1)
    if h.get("X-Hub-Solo-Mie") == "1":
        return False
    return bool(set(unquote(h.get("X-Hub-Gruppi") or "").split(",")) & GRUPPI_OK)


def completo(h):
    """Vista completa (SIM ferme, senza assegnatario, controlli, caricamenti) solo a chi è in COMPLETI; senza HUB (prova) sì."""
    if h.get("X-Hub-Utente") is None:
        return True
    return unquote(h.get("X-Hub-Login") or "").split("@")[0].lower() in COMPLETI


def vista_tutto(h, query):
    return completo(h) and (query.get("vista", ["direzione"])[0] == "tutto")


def chi(h):
    return unquote(h.get("X-Hub-Utente") or "")


class Gestore(BaseHTTPRequestHandler):
    def _json(self, codice, dati):
        b = json.dumps(dati, ensure_ascii=False).encode()
        self.send_response(codice)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _pagina(self):
        b = (QUI / "web" / "index.html").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _ok(self):
        if autorizzato(self.headers, self.client_address[0]):
            return True
        self._json(403, {"error": "Questa sezione è riservata a Direzione e Amministrazione."})
        return False

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        p, q = u.path, parse_qs(u.query)
        if p in ("/", "/index.html"):
            return self._pagina() if self._ok() else None
        if not self._ok():
            return
        c = A.apri()
        try:
            if p == "/api/me":
                return self._json(200, {"completo": completo(self.headers)})
            tutto = vista_tutto(self.headers, q)
            if p == "/api/schede":
                if not tutto:                       # vista Direzione: solo le linee con una persona assegnata e non ferme, nessun costo per fattura
                    return self._json(200, {"schede": [x for x in A.schede(c) if x.get("assegnatario") and not x.get("ferma")], "nomi": [], "costi": []})
                return self._json(200, {"schede": A.schede(c), "nomi": A.nomi_noti(c), "costi": A.riepilogo_costi(c)})
            if p == "/api/persone":
                return self._json(200, {"persone": A.persone(c)})
            if p == "/api/controlli":
                if not tutto:
                    return self._json(403, {"error": "Vista riservata."})
                k = A.controlli(c)
                return self._json(200, {"senza_assegnatario": k["senza_assegnatario"], "ferme": k["ferme"], "in_elenco_non_fatturati": k["in_elenco_non_fatturati"]})
            self._json(404, {"error": "non trovato"})
        finally:
            c.close()

    def do_POST(self):
        if not self._ok():
            return
        if not completo(self.headers):
            return self._json(403, {"error": "Solo la vista completa può modificare o caricare."})
        n = int(self.headers.get("Content-Length") or 0)
        c = A.apri()
        try:
            if self.path == "/api/assegna":
                d = json.loads(self.rfile.read(n) or b"{}")
                if not re.fullmatch(r"[\d +]{6,16}", str(d.get("numero", ""))):
                    return self._json(400, {"error": "Numero non valido."})
                A.assegna(c, d["numero"], d.get("nome", ""), chi(self.headers))
                return self._json(200, {"ok": True})
            if self.path.startswith("/api/carica"):
                if n > 40 * 1024 * 1024:
                    return self._json(413, {"error": "File troppo grande."})
                dati = self.rfile.read(n)
                nome = re.sub(r"[^\w.\-]", "_", unquote(self.headers.get("X-Nome-File") or "documento.pdf"))
                with tempfile.TemporaryDirectory() as t:
                    f = Path(t) / nome
                    f.write_bytes(dati)
                    if nome.lower().endswith(".xlsx"):
                        a, b = A.importa_elenco(c, f)
                        return self._json(200, {"ok": True, "messaggio": f"Elenco letto: {a} cellulari, {b} interni (le assegnazioni manuali restano)."})
                    try:
                        esito = A.importa_documento(c, f)
                    except Exception as e:
                        return self._json(400, {"error": f"Non riconosco il file: {e}"})
                    if esito == "nuovo":
                        (A.DATI / "arrivi").mkdir(exist_ok=True)
                        (A.DATI / "arrivi" / nome).write_bytes(dati)
                    return self._json(200, {"ok": True, "messaggio": "Documento caricato." if esito == "nuovo" else "Documento già presente: niente da fare."})
            self._json(404, {"error": "non trovato"})
        finally:
            c.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8091)
    ap.add_argument("--indirizzo", default="127.0.0.1")
    a = ap.parse_args()
    print(f"SICIET Telefonia su http://{a.indirizzo}:{a.porta}")
    ThreadingHTTPServer((a.indirizzo, a.porta), Gestore).serve_forever()
