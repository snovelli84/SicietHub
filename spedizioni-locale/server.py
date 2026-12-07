"""SICIET Spedizioni: entrate del materiale di commessa e controllo qualità (tablet e telefono)."""
import argparse
import csv
import io
import json
import re
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse, unquote

import deposito as D

VERSIONE = "1.1 (04/12/2026)"
QUI = Path(__file__).resolve().parent
DESIGN = QUI.parent / "design"
UNO_ALLA_VOLTA = threading.Lock()


def esporta(d):
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Categoria", "Tag", "Descrizione", "Description", "Materiale", "Material", "Misure mm", "Circuito",
                "Giunti", "Flange a squadra", "Lati C x D (mm)", "Diametro (mm)", "Peso (kg)", "Pallet", "Q.tà attesa", "Q.tà arrivata", "UM", "Stato", "Spedizione/DDT", "Ultimo operatore", "Quando",
                "Difetti", "Azione", "Nota controllo", "Avviso"])
    sped = {s["id"]: f"{s['data']} {s['ddt']}".strip() for s in d["spedizioni"]}
    sicuro = lambda s: "'" + s if str(s).startswith(("=", "+", "-", "@")) else s
    n = lambda x: f"{x:g}".replace(".", ",")
    for v in d["voci"]:
        validi = [e for e in v["eventi"] if not e["annullato"]]
        u = validi[-1] if validi else {}
        arr = [sped.get(e["spedizione"], "") for e in validi if e["tipo"] == "arrivo"]
        w.writerow([sicuro(str(x)) for x in (v["categoria"], v["codice"], v["desc_it"], v["desc_en"], v["mat_it"], v["mat_en"],
                    v["misure"], v["circuito"], v["giunti"], v["flange_previste"] or "", v["bocca2"], v["diametro"],
                             str(v["peso"] or "").replace(".", ","),
                    next((x[7:] for x in v["note"].split(" · ") if x.startswith("Pallet ")), ""), n(v["qta"]), n(v["arrivata"]), v["um"], v["stato"],
                    " + ".join(arr), u.get("chi", ""), u.get("quando", ""), u.get("difetti") or "", u.get("azione") or "",
                    u.get("nota") or "", v["avviso"])])
    return ("﻿" + out.getvalue()).encode("utf-8")


def chi_hub(richiesta):
    """Il nome passato dall'HUB; vale solo se la richiesta arriva dal Mac mini stesso."""
    n = richiesta.headers.get("X-Hub-Utente")
    return unquote(n)[:60] if n and richiesta.client_address[0] == "127.0.0.1" else ""


class Gestore(BaseHTTPRequestHandler):
    server_version = "SICIET-Spedizioni/0.1"

    def log_message(self, fmt, *args):
        print(f"{datetime.now().isoformat(timespec='seconds')} {self.client_address[0]} {fmt % args}")

    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8", nome=None):
        dati = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if nome:
            self.send_header("Content-Disposition", f'attachment; filename="{nome}"')
        self.end_headers()
        self.wfile.write(dati)

    def do_GET(self):
        u = urlparse(self.path)
        commessa = parse_qs(u.query).get("commessa", [""])[0]
        try:
            if u.path == "/":
                return self._invia(200, (QUI / "web/index.html").read_bytes(), "text/html; charset=utf-8")
            if u.path == "/senzarete.js":
                return self._invia(200, (QUI / "web/senzarete.js").read_bytes(), "text/javascript; charset=utf-8")
            if u.path == "/api/stato":
                return self._invia(200, {"versione": VERSIONE, "commesse": D.commesse()})
            if u.path in ("/api/dati", "/api/esporta"):
                if commessa not in D.commesse():
                    raise ValueError("Commessa sconosciuta.")
                if u.path == "/api/dati":
                    return self._invia(200, D.tutto(commessa))
                return self._invia(200, esporta(D.tutto(commessa)), "text/csv; charset=utf-8", f"materiale-{commessa}.csv")
            m = re.fullmatch(r"/foto/([\d\-]+\.jpg)", u.path)
            e = re.fullmatch(r"/etichetta/([A-Za-z0-9]+)/(SS-[A-Z]{2}-\d{3}\.jpg)", u.path)
            if e and (D.DATI / "etichette" / e[1] / e[2]).is_file():
                return self._invia(200, (D.DATI / "etichette" / e[1] / e[2]).read_bytes(), "image/jpeg")
            g = re.fullmatch(r"/flangia/([A-Za-z0-9]+)/((?:FC\d+|SS-[A-Z]{2}-\d{3})_\d\.jpg)", u.path)
            if g and (D.DATI / "flange" / g[1] / g[2]).is_file():
                return self._invia(200, (D.DATI / "flange" / g[1] / g[2]).read_bytes(), "image/jpeg")
            if m and (D.DATI / "foto" / m[1]).is_file():
                return self._invia(200, (D.DATI / "foto" / m[1]).read_bytes(), "image/jpeg")
            m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", u.path)
            if m and (DESIGN / m[1]).is_file():
                tipo = {"css": "text/css; charset=utf-8", "svg": "image/svg+xml", "png": "image/png"}[m[2]]
                return self._invia(200, (DESIGN / m[1]).read_bytes(), tipo)
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        except ValueError as e:
            return self._invia(400, {"error": str(e)})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", type(e).__name__, e)
            return self._invia(500, {"error": "Errore del servizio (vedi log)."})

    def _esegui(self, d):
        chi = chi_hub(self) or d.get("operatore", "")
        if self.path == "/api/spedizione":
            if d.get("commessa") not in D.commesse():
                raise ValueError("Commessa sconosciuta.")
            return {"id": D.nuova_spedizione(d["commessa"], d.get("data", ""), d.get("ddt", ""), d.get("nota", ""), chi)}
        if self.path == "/api/arrivo":
            return {"fatte": D.arrivo(d.get("voci", []), d.get("spedizione") or 0, chi, d.get("qta"))}
        if self.path == "/api/controllo":
            D.controllo(d.get("voce"), d.get("esito"), chi, d.get("nota", ""), d.get("difetti", []), d.get("azione", ""),
                        d.get("foto", ""), d.get("spedizione", 0), d.get("qta"))
        elif self.path == "/api/annulla":
            D.annulla(d.get("voce"), chi)
        else:
            return None
        return {"ok": True}

    def do_POST(self):
        # solo JSON: così un sito esterno aperto nel browser di un collega non può scrivere qui
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._invia(415, {"error": "Dati non validi."})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 9 * 1024 * 1024:
                return self._invia(413, {"error": "Dati vuoti o troppo grandi."})
            d = json.loads(self.rfile.read(n).decode("utf-8"))
            with UNO_ALLA_VOLTA:
                uid, fa = str(d.get("uid") or "")[:40], max(0, min(int(d.get("secondi_fa") or 0), 30 * 86400))
                gia = D.gia_ricevuta(uid)
                if gia is not None:                         # reinvio dalla coda: già registrata, non si ripete
                    return self._invia(200, gia)
                with D.avvenuto(fa):
                    risposta = self._esegui(d)
                if risposta is None:
                    return self._invia(404, {"error": "Richiesta sconosciuta."})
                D.ricevuta(uid, risposta)
                return self._invia(200, risposta)
        except (ValueError, TypeError, AttributeError) as e:
            return self._invia(400, {"error": str(e) or "Dati non validi."})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", type(e).__name__, e)
            return self._invia(500, {"error": "Errore del servizio (vedi log)."})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8086)
    ap.add_argument("--indirizzo", default="0.0.0.0")
    a = ap.parse_args()
    print(f"SICIET Spedizioni su http://{a.indirizzo}:{a.porta}/")
    ThreadingHTTPServer((a.indirizzo, a.porta), Gestore).serve_forever()


if __name__ == "__main__":
    main()
