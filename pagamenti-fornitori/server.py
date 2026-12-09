"""Server web locale di SICIET Pagamenti Fornitori (solo libreria standard di Python), porta 8082.

Pagine: /            elenco delle fatture fornitori da pagare, con filtri e dettaglio
API:    GET  /api/fatture                  ultima estrazione + soglia
        GET  /api/fattura/<documento_id>   testata e righe della fattura di acquisto (letta da Mago al momento)
        GET  /api/allegato/<allegato_id>   file dall'archivio documentale (solo allegati di acquisto, tramite la vista)
        GET  /api/impostazioni             POST /api/impostazioni (soglia; ogni modifica è registrata)
        POST /api/decisione                {fattura_id, commessa, esito, motivo, nota, identita}
        POST /api/amministrazione          {fattura_id, azione, nota, identita}
        GET  /api/storico/<fattura_id>     GET /api/mail (registro delle mail)
Modalità prova: l'identità la sceglie l'utente (nessun login). Con gli accessi AD l'identità verrà dal login."""
import argparse
import importlib.util
import json
import re
import threading
import unicodedata
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse, unquote

from pagamenti import aziende
from pagamenti import decisioni as DEC

RADICE = Path(__file__).resolve().parent
DATI, WEB = RADICE / "data", RADICE / "web"

DESIGN = RADICE.parent / "design"
_spec = importlib.util.spec_from_file_location("veste", DESIGN / "aziende.py")
VESTE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VESTE)
TIPI_DESIGN = {".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}


def file_design(percorso):
    """Foglio di stile e loghi comuni (cartella ../design), solo css/svg/png."""
    f = (DESIGN / percorso).resolve()
    if DESIGN.resolve() not in f.parents or f.suffix not in TIPI_DESIGN or not f.is_file():
        return None
    return f.read_bytes(), TIPI_DESIGN[f.suffix]
F_FATT, F_IMP, F_REG = DATI / "fatture.json", DATI / "impostazioni.json", DATI / "registro_modifiche.jsonl"
BLOCCO = threading.Lock()
TIPI_FILE = {".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8", ".csv": "text/csv; charset=utf-8",
             ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".jpeg": "image/jpeg", ".jpg": "image/jpeg",
             ".png": "image/png", ".zip": "application/zip", ".p7m": "application/pkcs7-mime"}


def _json(p, predefinito=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return predefinito


def impostazioni():
    pred = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))["impostazioni"]
    pred.update({k: v for k, v in (_json(aziende.percorso(F_IMP), {}) or {}).items() if k in pred})
    return pred


def salva(nuove, ip):
    if not isinstance(nuove, dict) or set(nuove) - {"soglia_euro"}:
        raise ValueError("impostazione non valida")
    s = nuove.get("soglia_euro")
    if isinstance(s, bool) or not isinstance(s, (int, float)) or not 0 <= s <= 1_000_000:
        raise ValueError("soglia_euro: numero da 0 a 1.000.000")
    with BLOCCO:
        prima = impostazioni()
        salvate = _json(aziende.percorso(F_IMP), {}) or {}
        salvate["soglia_euro"] = round(float(s), 2)
        DATI.mkdir(exist_ok=True)
        tmp = aziende.percorso(F_IMP).with_suffix(".tmp")
        tmp.write_text(json.dumps(salvate, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(aziende.percorso(F_IMP))
        if prima.get("soglia_euro") != salvate["soglia_euro"]:
            with aziende.percorso(F_REG).open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(quando=datetime.now().isoformat(timespec="seconds"), postazione=ip,
                                        modifiche=[f"soglia_euro: {prima.get('soglia_euro')} → {salvate['soglia_euro']}"]), ensure_ascii=False) + "\n")


def registro(n=20):
    try:
        return [json.loads(r) for r in aziende.percorso(F_REG).read_text(encoding="utf-8").splitlines()[-n:]][::-1]
    except FileNotFoundError:
        return []


def chi_hub(richiesta):
    """Il nome passato dall'HUB; vale solo se la richiesta arriva dal Mac mini stesso."""
    n = richiesta.headers.get("X-Hub-Utente")
    return unquote(n)[:60] if n and richiesta.client_address[0] == "127.0.0.1" else ""


def identita_hub(richiesta, valide):
    """Con l'HUB ognuno è solo se stesso: il proprio nome di responsabile e, se è in Amministrazione, quella voce."""
    nome = chi_hub(richiesta)
    if not nome:
        return None
    parole = lambda x: sorted(unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower().split())
    gruppi = unquote(richiesta.headers.get("X-Hub-Gruppi") or "").split(",")
    return [r for r in valide if (r == DEC.SENZA_CAPO and "R_Amministrazione" in gruppi) or parole(r) == parole(nome)]


def solo_mie(richiesta):
    return richiesta.headers.get("X-Hub-Solo-Mie") == "1" and richiesta.client_address[0] == "127.0.0.1"


def vista_capo(fatture, mie):
    """Le sole fatture con una quota del capo, e di ciascuna solo le sue quote."""
    out = []
    for f in fatture:
        quote_mie = [q for q in f["commesse"] if q["responsabile"] in mie]
        if quote_mie:
            out.append(dict(f, commesse=quote_mie, responsabili=[r for r in f["responsabili"] if r in mie]))
    return out


class Gestore(BaseHTTPRequestHandler):
    server_version = "SICIET-Pagamenti/1.0"

    def log_message(self, fmt, *args):
        print(f"{datetime.now().isoformat(timespec='seconds')} {self.client_address[0]} {fmt % args}")

    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8", extra=None):
        dati = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if tipo.startswith("text/html"):
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-src 'self'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dati)

    def _instrada(self, metodo):
        """/icem/... serve ICEM: stessi percorsi, dati separati."""
        if self.path == "/icem":
            self.send_response(301)
            self.send_header("Location", "/icem/")
            self.end_headers()
            return
        azienda, self.path = VESTE.separa(self.path)
        if solo_mie(self) and azienda != "siciet":
            return self._invia(403, {"errore": "non disponibile"})
        with aziende.per(azienda):
            metodo()

    def do_GET(self):
        self._instrada(self._get)

    def do_POST(self):
        self._instrada(self._post)

    def _mie_fatture(self):
        """-> (nomi del capo, fatture che può vedere)"""
        fatt = DEC.applica_riassegnazioni((_json(aziende.percorso(F_FATT)) or {}).get("fatture", []))
        mie = set(identita_hub(self, {r for x in fatt for r in x["responsabili"]}) or [])
        return mie, vista_capo(fatt, mie)

    def _permesso_al_capo(self, percorso):
        if percorso in ("/", "/index.html", "/api/fatture") or percorso.startswith("/design/"):
            return True
        m = re.fullmatch(r"/api/(storico|fattura|allegato)/(\d{1,10})", percorso)
        if not m:
            return False
        fatture, n = self._mie_fatture()[1], int(m[2])
        if m[1] == "storico":
            return any(f["id"] == n for f in fatture)
        if m[1] == "fattura":
            return any(f["documento_id"] == n for f in fatture)
        return any(a["id"] == n for f in fatture for a in f["allegati"] + [x for o in f["ordini"] for x in o["allegati"]])

    def _get(self):
        u = urlparse(self.path)
        try:
            if solo_mie(self) and not self._permesso_al_capo(u.path):
                return self._invia(403, {"errore": "non disponibile"})
            if u.path in ("/", "/index.html"):
                return self._invia(200, VESTE.vesti((WEB / "index.html").read_text(encoding="utf-8"), aziende.corrente()).encode("utf-8"), "text/html; charset=utf-8")
            if u.path.startswith("/design/"):
                d = file_design(u.path[len("/design/"):])
                return self._invia(200, d[0], d[1]) if d else self._invia(404, {"errore": "file non trovato"})
            if u.path == "/api/fatture":
                d = _json(aziende.percorso(F_FATT))
                if d is None:
                    return self._invia(503, {"errore": "Nessuna estrazione disponibile: eseguire `python -m pagamenti.mago`."})
                DEC.applica_riassegnazioni(d["fatture"])
                imp = impostazioni(); d["impostazioni"] = imp
                dec, amm = DEC.attive(), DEC.ultime_azioni_amm()
                for f in d["fatture"]:
                    for q in f["commesse"]:
                        x = dec.get((f["id"], q["commessa"]))
                        q["decisione"] = {k: x[k] for k in ("esito", "motivo", "nota", "chi", "quando")} if x else None
                    f["stato"] = DEC.stato(f, dec, amm, float(imp["soglia_euro"]))
                    f["amministrazione"] = {k: amm[f["id"]][k] for k in ("azione", "nota", "chi", "quando")} if f["id"] in amm else None
                d["autorizzazioni"] = dict(modalita_prova=DEC.A["modalita_prova"], motivi=DEC.A["motivi_non_autorizzo"],
                                           invio_mail=DEC.A["invio_mail"], mail_amministrazione=DEC.A["mail_amministrazione"],
                                           identita=[DEC.SENZA_CAPO] + sorted({r for f in d["fatture"] for r in f["responsabili"]} - {DEC.SENZA_CAPO}))
                nomi = {r for f in d["fatture"] for r in f["responsabili"]} | set(d.get("capi_elenco") or [])
                d["riassegna"] = dict(abilitato=self._puo_riassegnare() is not False and not solo_mie(self),
                                      hub=chi_hub(self) != "", scelta=sorted(nomi - {DEC.SENZA_CAPO}) + [DEC.SENZA_CAPO])
                mie = identita_hub(self, d["autorizzazioni"]["identita"])
                if mie is not None:
                    d["autorizzazioni"].update(identita=mie, dal_dominio=True)
                if solo_mie(self):
                    d["fatture"] = vista_capo(d["fatture"], set(d["autorizzazioni"]["identita"]))
                    d["impostazioni"] = {"soglia_euro": d["impostazioni"]["soglia_euro"]}
                    d["autorizzazioni"].pop("mail_amministrazione", None)
                    d["solo_mie"] = True
                return self._invia(200, d)
            if u.path == "/api/impostazioni":
                return self._invia(200, dict(impostazioni=impostazioni(), registro=registro()))
            if u.path == "/api/mail":
                return self._invia(200, DEC.registro_mail())
            m = re.fullmatch(r"/api/storico/(\d{1,10})", u.path)
            if m:
                s = DEC.storico(int(m.group(1)))
                if solo_mie(self):
                    mie = self._mie_fatture()[0]
                    s = dict(decisioni=[x for x in s["decisioni"] if x["responsabile"] in mie], amministrazione=s["amministrazione"], mail=[])
                return self._invia(200, s)
            m = re.fullmatch(r"/api/fattura/(\d{1,10})", u.path)
            if m:
                from pagamenti import mago
                d = mago.dettaglio(int(m.group(1)))
                return self._invia(200, d) if d else self._invia(404, {"errore": "fattura non trovata"})
            m = re.fullmatch(r"/api/allegato/(\d{1,10})", u.path)
            if m:
                from pagamenti import mago
                a = mago.allegato(int(m.group(1)))
                if not a:
                    return self._invia(404, {"errore": "allegato non trovato"})
                tipo = TIPI_FILE.get(a["estensione"], "application/octet-stream")
                modo = "inline" if a["estensione"] == ".pdf" else "attachment"
                nome = re.sub(r"[^\w.\- ]", "_", a["nome"])[:120] or "allegato"
                return self._invia(200, a["contenuto"], tipo, {"Content-Disposition": f"{modo}; filename*=UTF-8''{quote(nome)}"})
            return self._invia(404, {"errore": "pagina non trovata"})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", repr(e))
            return self._invia(500, {"errore": "errore interno (vedi log del server)"})

    def _corpo(self, massimo=20_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > massimo:
            raise ValueError("richiesta vuota o troppo grande")
        d = json.loads(self.rfile.read(n).decode("utf-8"))
        if not isinstance(d, dict):
            raise ValueError("formato non valido")
        return d

    def _fattura_e_identita(self, d):
        fatt = DEC.applica_riassegnazioni((_json(aziende.percorso(F_FATT)) or {}).get("fatture", []))
        f = next((x for x in fatt if x["id"] == d.get("fattura_id")), None)
        if not f:
            raise ValueError("fattura non trovata (forse già pagata)")
        ident = str(d.get("identita") or "")
        valide = {DEC.SENZA_CAPO} | {r for x in fatt for r in x["responsabili"]}
        mie = identita_hub(self, valide)
        if ident not in (valide if mie is None else mie):
            raise PermissionError("identità non valida")
        return f, ident

    def _puo_riassegnare(self):
        """Con l'HUB: solo chi è nell'elenco di Direzione o in un gruppo ammesso. Senza HUB: None (vale l'identità scelta: Amministrazione)."""
        nome = chi_hub(self)
        if not nome:
            return None
        conf = DEC.A["riassegnano_il_capo"]
        parole = lambda x: sorted(unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower().split())
        gruppi = set(unquote(self.headers.get("X-Hub-Gruppi") or "").split(","))
        return any(parole(n) == parole(nome) for n in conf["nomi"]) or bool(gruppi & set(conf["gruppi"]))

    def _post(self):
        p = urlparse(self.path).path
        if p == "/api/riassegna" and not solo_mie(self):
            try:
                d = self._corpo()
                fatt = DEC.applica_riassegnazioni((_json(aziende.percorso(F_FATT)) or {}).get("fatture", []))
                dati = _json(aziende.percorso(F_FATT)) or {}
                perm = self._puo_riassegnare()
                if perm is False or (perm is None and str(d.get("identita") or "") != DEC.SENZA_CAPO):
                    raise PermissionError("riservato a Direzione e Amministrazione")
                commessa = str(d.get("commessa") or "")
                originale = next((q.get("responsabile_mago", q["responsabile"]) for f in fatt for q in f["commesse"] if q["commessa"] == commessa), None)
                if originale is None:
                    raise ValueError("commessa non presente tra le fatture")
                validi = {r for f in fatt for r in f["responsabili"]} | set(dati.get("capi_elenco") or []) | {DEC.SENZA_CAPO}
                chi = chi_hub(self) or str(d.get("identita") or "")
                DEC.riassegna(commessa, d.get("responsabile"), validi, originale, d.get("nota"), chi, self.client_address[0])
                return self._invia(200, {"ok": True})
            except PermissionError as e:
                return self._invia(403, {"errore": str(e)})
            except (ValueError, json.JSONDecodeError) as e:
                return self._invia(400, {"errore": str(e)})
        if solo_mie(self) and p != "/api/decisione":
            return self._invia(403, {"errore": "non disponibile"})
        if p in ("/api/decisione", "/api/amministrazione"):
            try:
                d = self._corpo()
                f, ident = self._fattura_e_identita(d)
                if p == "/api/decisione":
                    if abs(f["da_pagare"]) < float(impostazioni()["soglia_euro"]):
                        raise ValueError("fattura sotto soglia: non serve l'autorizzazione")
                    DEC.decidi(f, str(d.get("commessa") or ""), d.get("esito"), d.get("motivo"), d.get("nota"), ident, self.client_address[0])
                else:
                    DEC.azione_amministrazione(f["id"], d.get("azione"), d.get("nota"), ident, self.client_address[0])
                return self._invia(200, {"ok": True})
            except PermissionError as e:
                return self._invia(403, {"errore": str(e)})
            except (ValueError, json.JSONDecodeError) as e:
                return self._invia(400, {"errore": str(e)})
        if p != "/api/impostazioni":
            return self._invia(404, {"errore": "pagina non trovata"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 10_000:
                return self._invia(400, {"errore": "richiesta vuota o troppo grande"})
            salva(json.loads(self.rfile.read(n).decode("utf-8")), self.client_address[0])
            return self._invia(200, {"ok": True, "impostazioni": impostazioni()})
        except (ValueError, json.JSONDecodeError) as e:
            return self._invia(400, {"errore": str(e)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8082)
    ap.add_argument("--indirizzo", default="0.0.0.0")
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.indirizzo, a.porta), Gestore)
    print(f"SICIET Pagamenti Fornitori su http://{a.indirizzo}:{a.porta}/")
    srv.serve_forever()


if __name__ == "__main__":
    main()
