"""SICIET HR – presenze e rapportini (solo libreria standard), porta 8085.

Incrocia i cartellini esportati da Sfera con i rapportini di Mago (sola lettura) e raccoglie le causali.
Per ora senza password, su decisione aziendale: arriveranno gli accessi AD."""
import argparse
import base64
import csv
import importlib.util
import io
import json
import re
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import archivio as A
import cartellini as C
import da_mago as M
import incrocio as I
import riepilogo as R

VERSIONE = "2.3 (03/12/2026)"
QUI = Path(__file__).resolve().parent
DESIGN = QUI.parent / "design"
_spec = importlib.util.spec_from_file_location("veste", DESIGN / "aziende.py")      # selettore SICIET / ICEM
VESTE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VESTE)


def mesi_disponibili():
    """I mesi con cartellini, più il mese in corso (si controllano i rapportini anche senza cartellini)."""
    return sorted(set(A.mesi()) | {date.today().isoformat()[:7]}, reverse=True) if A.mesi() else []


def configurazione(persone, nomi):
    cfg = A.persone()
    for p in persone:                               # chi è nuovo si abbina per nome
        cfg.setdefault(p["badge"], dict(codici=I.abbina(p, nomi), amministrativo=False))
    return cfg


def organico():
    """I dipendenti: chi ha timbrature o rapportini nel mese dei cartellini più recenti."""
    cart = A.cartellini(A.mesi()[0])
    nomi, ore = M.rapportini(cart["mese"])
    return I.attivi(cart, configurazione(cart["persone"], nomi), ore)


def mese_completo(mese):
    if mese not in mesi_disponibili():
        raise ValueError("Mese non disponibile.")
    cart = A.cartellini(mese)
    base = None if cart else organico()
    nomi, ore = M.rapportini(mese)
    cfg = configurazione(cart["persone"] if cart else base, nomi)
    persone_mese = I.attivi(cart, cfg, ore) if cart else base
    riep = A.riepilogo(mese)
    persone = I.prospetto(mese, persone_mese, cart, cfg, ore, A.causali(), riep)
    for p in persone:
        p["azienda"] = cfg.get(p["badge"], {}).get("azienda", "siciet")
        orig = dict(cognome=p["cognome"], nome=p["nome"])
        p["nomi_mago"] = [f"{c} {nomi.get(c, '')}".strip() for c in p["codici"]]
        p["proposte"] = [dict(codice=c, nome=nomi[c]) for c in I.simili(orig, nomi)] if p["da_abbinare"] else []
    return dict(mese=mese, persone=persone, caricato_il=(cart or {}).get("caricato_il", ""), stampato_il=(cart or {}).get("stampato_il", ""),
                riepilogo_il=(riep or {}).get("caricato_il", ""),
                mago_letto_il=datetime.now().isoformat(timespec="seconds"), causali=I.CAUSALI)


def esporta(d):
    hm = lambda m: "" if m is None else f"{m // 60}:{m % 60:02d}"
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Cognome", "Nome", "Tipo", "Data", "Giorno", "Timbrature", "Ore timbrate", "Ore presunte", "Ipotesi", "Ore Sfera", "Ore Mago", "Ore Excel", "Sigla Excel", "Commesse Excel", "Stato", "Manca rapportino", "Manca timbratura", "Excel/Mago", "Timbrature: cosa manca", "Causale", "Causale da", "Nota"])
    sicuro = lambda s: "'" + s if str(s).startswith(("=", "+", "-", "@")) else s         # niente formule in Excel
    for p in sorted(d["persone"], key=lambda x: (x["cognome"], x["nome"])):
        for g in p["giorni"]:
            w.writerow([sicuro(p["cognome"]), sicuro(p["nome"]), "amministrativo" if p["amministrativo"] else "con rapportini",
                        "/".join(reversed(g["data"].split("-"))), g["g"], " ".join(g["timbrature"]),
                        hm(g["minuti_certi"]), hm(g["minuti_presunti"]), g["ipotesi"], str(g["ore_cartellino"]).replace(".", ","), str(g["ore_rapportino"]).replace(".", ","),
                        "" if g["ore_excel"] is None else str(g["ore_excel"]).replace(".", ","), sicuro(g["sigla"]),
                        sicuro(" ".join(f"{c}={o:g}" for c, o in g["commesse"])),
                        "giustificato" if g["giustificato"] else g["stato"], "sì" if g["manca_rapportino"] else "", "sì" if g["manca_timbratura"] else "", g["diff"], sicuro(g["dettaglio"]), g["causale"], g["origine"], sicuro(g["nota"])])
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
        if self.path == "/icem":
            self.send_response(301)
            self.send_header("Location", "/icem/")
            self.end_headers()
            return
        azienda, percorso = VESTE.separa(self.path)
        u = urlparse(percorso)
        mese = parse_qs(u.query).get("mese", [""])[0]
        try:
            if u.path == "/":
                return self._invia(200, VESTE.vesti((QUI / "web/index.html").read_text(encoding="utf-8"), azienda).encode("utf-8"), "text/html; charset=utf-8")
            if u.path == "/api/stato":
                return self._invia(200, {"versione": VERSIONE, "mesi": mesi_disponibili()})
            if u.path == "/api/mese":
                return self._invia(200, mese_completo(mese))
            if u.path == "/api/commesse":
                q = parse_qs(u.query)
                persona, giorno = q.get("persona", [""])[0], q.get("giorno", [""])[0]
                datetime.strptime(giorno, "%Y-%m-%d")
                # i codici Mago sono quelli abbinati in HR, mai presi dalla richiesta
                codici = A.persone().get(persona, {}).get("codici")
                if codici is None:
                    codici = next((p["codici"] for p in mese_completo(giorno[:7])["persone"] if p["badge"] == persona), [])
                return self._invia(200, {"righe": M.commesse(codici, giorno)})
            if u.path == "/api/esporta":
                d = mese_completo(mese)                  # ogni azienda esporta i propri dipendenti
                d["persone"] = [p for p in d["persone"] if p["azienda"] == azienda]
                return self._invia(200, esporta(d), "text/csv; charset=utf-8", f"presenze-{azienda}-{mese}.csv")
            m = re.fullmatch(r"/design/((?:logo/(?:icem/)?)?[\w\-]+\.(css|svg|png))", u.path)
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
        percorso = urlparse(VESTE.separa(self.path)[1]).path
        if percorso not in ("/api/cartellini", "/api/riepilogo", "/api/persona", "/api/causale"):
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
            if percorso == "/api/riepilogo":
                xls = base64.b64decode(d.get("xls") or "", validate=True)
                if not xls.startswith(b"\xd0\xcf\x11\xe0"):
                    raise ValueError("Serve il riepilogo ore in formato .xls.")
                r = R.leggi(xls)
                if not A.mesi():
                    raise ValueError("Carica prima i cartellini Sfera.")
                collegati = set(I.collega_excel(organico(), r["persone"]).values())
                r["persone"] = {n: v for n, v in r["persone"].items() if n in collegati}   # solo i dipendenti
                A.salva_riepilogo(r, chi, da)
                return self._invia(200, {"mese": r["mese"], "persone": len(r["persone"]), "cartellini": r["mese"] in mesi_disponibili()})
            if percorso == "/api/persona":
                A.salva_persona(d.get("badge"), [str(x).strip() for x in d.get("codici", []) if str(x).strip()], d.get("amministrativo"), chi, da, d.get("azienda"))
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
