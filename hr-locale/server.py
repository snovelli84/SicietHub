"""SICIET HR – presenze e rapportini (solo libreria standard), porta 8085.

Incrocia i cartellini esportati da Sfera con i rapportini di Mago (sola lettura) e raccoglie le causali.
Per ora senza password, su decisione aziendale: arriveranno gli accessi AD."""
import argparse
import base64
import csv
import io
import json
import re
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import archivio as A
import cartellini as C
import da_mago as M
import incrocio as I

VERSIONE = "1.0 (03/12/2026)"
QUI = Path(__file__).resolve().parent
DESIGN = QUI.parent / "design"


def mese_completo(mese):
    cart = A.cartellini(mese)
    if not cart:
        raise ValueError("Mese non caricato.")
    nomi, ore = M.rapportini(mese)
    cfg = A.persone()
    for p in cart["persone"]:                       # chi è nuovo si abbina per nome
        cfg.setdefault(p["badge"], dict(codici=I.abbina(p, nomi), amministrativo=False))
    persone = I.prospetto(cart, cfg, ore, A.causali())
    for p in persone:
        orig = next(x for x in cart["persone"] if x["badge"] == p["badge"])
        p["nomi_mago"] = [f"{c} {nomi.get(c, '')}".strip() for c in p["codici"]]
        p["proposte"] = [dict(codice=c, nome=nomi[c]) for c in I.simili(orig, nomi)] if p["da_abbinare"] else []
    return dict(mese=mese, persone=persone, caricato_il=cart.get("caricato_il", ""), stampato_il=cart["stampato_il"],
                mago_letto_il=datetime.now().isoformat(timespec="seconds"), causali=I.CAUSALI)


def esporta(d):
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Cognome", "Nome", "Tipo", "Data", "Giorno", "Timbrature", "Ore cartellino", "Ore rapportino", "Stato", "Causale", "Nota"])
    sicuro = lambda s: "'" + s if str(s).startswith(("=", "+", "-", "@")) else s         # niente formule in Excel
    for p in sorted(d["persone"], key=lambda x: (x["cognome"], x["nome"])):
        for g in p["giorni"]:
            w.writerow([sicuro(p["cognome"]), sicuro(p["nome"]), "amministrativo" if p["amministrativo"] else "con rapportini",
                        "/".join(reversed(g["data"].split("-"))), g["g"], " ".join(g["timbrature"]),
                        str(g["ore_cartellino"]).replace(".", ","), str(g["ore_rapportino"]).replace(".", ","),
                        g["stato"], g["causale"], sicuro(g["nota"])])
    return ("﻿" + out.getvalue()).encode("utf-8")


class Gestore(BaseHTTPRequestHandler):
    server_version = "SICIET-HR/1.0"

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
        mese = parse_qs(u.query).get("mese", [""])[0]
        try:
            if u.path == "/":
                return self._invia(200, (QUI / "web/index.html").read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/stato":
                return self._invia(200, {"versione": VERSIONE, "mesi": A.mesi()})
            if u.path == "/api/mese":
                return self._invia(200, mese_completo(mese))
            if u.path == "/api/esporta":
                return self._invia(200, esporta(mese_completo(mese)), "text/csv; charset=utf-8", f"presenze-{mese}.csv")
            m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", u.path)
            if m and (DESIGN / m.group(1)).is_file():
                tipo = {"css": "text/css; charset=utf-8", "svg": "image/svg+xml", "png": "image/png"}[m.group(2)]
                return self._invia(200, (DESIGN / m.group(1)).read_bytes(), tipo)
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        except ValueError as e:
            return self._invia(400, {"error": str(e)})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", type(e).__name__, e)
            return self._invia(502, {"error": "Errore (Mago non risponde?): riprova tra poco."})

    def do_POST(self):
        percorso = urlparse(self.path).path
        if percorso not in ("/api/cartellini", "/api/persona", "/api/causale"):
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        # solo JSON: così un sito esterno aperto nel browser di un collega non può scrivere qui
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._invia(415, {"error": "Dati non validi."})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 15 * 1024 * 1024:
                return self._invia(413, {"error": "File vuoto o troppo grande."})
            d = json.loads(self.rfile.read(n).decode("utf-8"))
            chi, da = str(d.get("operatore") or "")[:60], self.client_address[0]
            if percorso == "/api/cartellini":
                pdf = base64.b64decode(d.get("pdf") or "", validate=True)
                if not pdf.startswith(b"%PDF"):
                    raise ValueError("Serve il PDF dei cartellini di Sfera.")
                c = C.leggi(C.testo_pdf(pdf))
                A.salva_cartellini(c, chi, da)
                return self._invia(200, {"mese": c["mese"], "persone": len(c["persone"])})
            if percorso == "/api/persona":
                A.salva_persona(d.get("badge"), [str(x).strip() for x in d.get("codici", []) if str(x).strip()], d.get("amministrativo"), chi, da)
            else:
                A.salva_causale(d.get("badge"), d.get("data"), d.get("causale", ""), d.get("nota", ""), chi, da)
            return self._invia(200, {"ok": True})
        except (ValueError, TypeError, AttributeError) as e:
            return self._invia(400, {"error": str(e) or "Dati non validi."})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", type(e).__name__, e)
            return self._invia(500, {"error": "Errore del servizio (vedi log)."})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8085)
    ap.add_argument("--indirizzo", default="0.0.0.0")
    a = ap.parse_args()
    print(f"SICIET HR su http://{a.indirizzo}:{a.porta}/")
    ThreadingHTTPServer((a.indirizzo, a.porta), Gestore).serve_forever()


if __name__ == "__main__":
    main()
