"""Server web locale di SICIET CashFlow Aziendale (solo libreria standard di Python).

Pagine: /  (cruscotto)   /impostazioni
API:    GET  /api/cashflow?orizzonte=24&scaduto=mese_corrente&scaduto_manuali=escluso&solvibilita_bassa=1&banca=010
        GET  /api/impostazioni      POST /api/impostazioni (JSON; ogni modifica è registrata in data/registro_modifiche.jsonl)
Dati: data/estrazione.json (scritto da `python -m cashflow.estrai`, ogni 30 minuti via launchd).
Per ora nessun login (decisione: trasparenza); quando ci saranno gli accessi AD qui si aggiunge l'autenticazione."""
import argparse
import json
import re
import threading
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from cashflow import calcola as K

RADICE = Path(__file__).resolve().parent
DATI = RADICE / "data"
WEB = RADICE / "web"
LIB = RADICE.parent / "dashboard-commesse" / "web" / "lib"
LIB_AMMESSE = {"chart.umd.js", "xlsx.mini.min.js"}

DESIGN = RADICE.parent / "design"
TIPI_DESIGN = {".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}


def file_design(percorso):
    """Foglio di stile e loghi comuni (cartella ../design), solo css/svg/png."""
    f = (DESIGN / percorso).resolve()
    if DESIGN.resolve() not in f.parents or f.suffix not in TIPI_DESIGN or not f.is_file():
        return None
    return f.read_bytes(), TIPI_DESIGN[f.suffix]
F_ESTR, F_IMP, F_REG = DATI / "estrazione.json", DATI / "impostazioni.json", DATI / "registro_modifiche.jsonl"
BLOCCO = threading.Lock()
RE_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_CONTO = re.compile(r"^[A-Za-z0-9._-]{1,20}$")


def _json(p, predefinito=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return predefinito


def predefinite():
    return json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))


def stato():
    estr = _json(F_ESTR)
    if estr is None:
        raise RuntimeError("Nessuna estrazione disponibile: eseguire `python -m cashflow.estrai`.")
    pred = predefinite()
    imp = K.impostazioni_effettive(pred, _json(F_IMP, {}), estr)
    return estr, pred, imp


# ---------------------------------------------------------------- validazione delle impostazioni
class Errore(ValueError):
    pass


def _num(v, nome, minimo=None):
    if v is None or v == "":
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise Errore(f"{nome}: numero non valido")
    if minimo is not None and v < minimo:
        raise Errore(f"{nome}: deve essere almeno {minimo}")
    return round(float(v), 2)


def _data(v, nome):
    if v in (None, ""):
        return None
    if not isinstance(v, str) or not RE_DATA.match(v):
        raise Errore(f"{nome}: data non valida (aaaa-mm-gg)")
    date.fromisoformat(v)
    return v


def _testo(v, nome, lung):
    if v in (None, ""):
        return ""
    if not isinstance(v, str):
        raise Errore(f"{nome}: testo non valido")
    return v.strip()[:lung]


def valida(nuove, attuali):
    out = {}
    if "orizzonte_mesi" in nuove:
        n = nuove["orizzonte_mesi"]
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 60:
            raise Errore("orizzonte_mesi: da 1 a 60")
        out["orizzonte_mesi"] = n
    for k in ("scaduto", "scaduto_manuali"):
        if k in nuove:
            if nuove[k] not in ("mese_corrente", "escluso"):
                raise Errore(f"{k}: valore non valido")
            out[k] = nuove[k]
    for k in ("includi_solvibilita_bassa", "ignora_saldo_banca_mago"):
        if k in nuove:
            if not isinstance(nuove[k], bool):
                raise Errore(f"{k}: vero/falso")
            out[k] = nuove[k]
    if "banche" in nuove:
        if not isinstance(nuove["banche"], dict):
            raise Errore("banche: formato non valido")
        banche = {}
        for cod, b in nuove["banche"].items():
            if cod not in attuali["banche"] or not isinstance(b, dict):
                raise Errore(f"banca sconosciuta: {cod}")
            conti = b.get("conti") or []
            if not isinstance(conti, list) or len(conti) > 10 or any(not isinstance(c, str) or not RE_CONTO.match(c) for c in conti):
                raise Errore(f"banca {cod}: conti non validi")
            modo = b.get("modo", "proposta")
            if modo not in ("proposta", "confermato", "escluso"):
                raise Errore(f"banca {cod}: modo non valido")
            imp, dt = _num(b.get("importo"), f"banca {cod} importo"), _data(b.get("data"), f"banca {cod} data")
            if modo == "confermato" and (imp is None or dt is None):
                raise Errore(f"banca {cod}: per un saldo confermato servono importo e data")
            banche[cod] = dict(descrizione=attuali["banche"][cod].get("descrizione", cod), conti=conti, modo=modo, importo=imp,
                               data=dt, fido=_num(b.get("fido"), f"banca {cod} fido", 0) or 0, nota=_testo(b.get("nota"), "nota", 200),
                               confermato_il=_testo(b.get("confermato_il"), "confermato_il", 25))
        out["banche"] = banche
    if "voci_informative" in nuove:
        voci = nuove["voci_informative"]
        if not isinstance(voci, list) or len(voci) > 50:
            raise Errore("voci_informative: al massimo 50")
        out["voci_informative"] = [dict(descrizione=_testo(v.get("descrizione"), "descrizione", 100) or "(senza descrizione)",
                                        importo=_num(v.get("importo"), "importo"), data=_data(v.get("data"), "data"),
                                        nota=_testo(v.get("nota"), "nota", 200)) for v in voci if isinstance(v, dict)]
    if "categorie_manuali" in nuove:
        cats = nuove["categorie_manuali"]
        if not isinstance(cats, list) or len(cats) > 50:
            raise Errore("categorie_manuali: al massimo 50")
        out["categorie_manuali"] = [[_testo(c[0], "chiave", 40), _testo(c[1], "categoria", 60)]
                                    for c in cats if isinstance(c, list) and len(c) == 2 and str(c[0]).strip() and str(c[1]).strip()]
    return out


def differenze(prima, dopo):
    righe = []
    for k, v in dopo.items():
        if k == "banche":
            for cod, b in v.items():
                a = prima.get("banche", {}).get(cod, {})
                for campo in ("conti", "modo", "importo", "data", "fido"):
                    if a.get(campo) != b.get(campo):
                        righe.append(f"banca {cod} {campo}: {a.get(campo)!r} → {b.get(campo)!r}")
        elif prima.get(k) != v:
            righe.append(f"{k}: modificato" if isinstance(v, list) else f"{k}: {prima.get(k)!r} → {v!r}")
    return righe


def salva(nuove, ip):
    with BLOCCO:
        estr, pred, attuali = stato()
        valide = valida(nuove, attuali)
        salvate = _json(F_IMP, {}) or {}
        diff = differenze(attuali, valide)
        salvate.update(valide)
        DATI.mkdir(exist_ok=True)
        tmp = F_IMP.with_suffix(".tmp")
        tmp.write_text(json.dumps(salvate, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(F_IMP)
        if diff:
            with F_REG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(quando=datetime.now().isoformat(timespec="seconds"), postazione=ip, modifiche=diff),
                                   ensure_ascii=False) + "\n")
        return diff


def registro(n=30):
    try:
        righe = F_REG.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    return [json.loads(r) for r in righe[-n:]][::-1]


# ---------------------------------------------------------------- HTTP
class Gestore(BaseHTTPRequestHandler):
    server_version = "SICIET-CashFlow/1.0"

    def log_message(self, fmt, *args):
        print(f"{datetime.now().isoformat(timespec='seconds')} {self.client_address[0]} {fmt % args}")

    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8"):
        dati = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(dati)

    def do_GET(self):
        u = urlparse(self.path)
        try:
            if u.path in ("/", "/index.html"):
                return self._invia(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
            if u.path in ("/impostazioni", "/impostazioni.html"):
                return self._invia(200, (WEB / "impostazioni.html").read_bytes(), "text/html; charset=utf-8")
            if u.path.startswith("/design/"):
                d = file_design(u.path[len("/design/"):])
                return self._invia(200, d[0], d[1]) if d else self._invia(404, {"errore": "file non trovato"})
            if u.path.startswith("/lib/") and u.path[5:] in LIB_AMMESSE:
                return self._invia(200, (LIB / u.path[5:]).read_bytes(), "application/javascript; charset=utf-8")
            if u.path == "/api/cashflow":
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                filtri = dict(orizzonte=int(q["orizzonte"]) if q.get("orizzonte", "").isdigit() else None,
                              scaduto=q.get("scaduto") if q.get("scaduto") in ("mese_corrente", "escluso") else None,
                              scaduto_manuali=q.get("scaduto_manuali") if q.get("scaduto_manuali") in ("mese_corrente", "escluso") else None,
                              solvibilita_bassa=None if "solvibilita_bassa" not in q else q["solvibilita_bassa"] == "1",
                              banca=q.get("banca", "")[:10])
                estr, pred, imp = stato()
                return self._invia(200, K.calcola(estr, pred, imp, date.today(), filtri))
            if u.path == "/api/impostazioni":
                estr, pred, imp = stato()
                proposte = {cod: K.proposta_banca(b.get("conti") or [], estr.get("conti", [])) for cod, b in imp["banche"].items()}
                return self._invia(200, dict(impostazioni=imp, proposte=proposte, conti=estr.get("conti", []),
                                             estratto_il=estr.get("estratto_il"), registro=registro()))
            return self._invia(404, {"errore": "pagina non trovata"})
        except RuntimeError as e:
            return self._invia(503, {"errore": str(e)})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", repr(e))
            return self._invia(500, {"errore": "errore interno"})

    def do_POST(self):
        if urlparse(self.path).path != "/api/impostazioni":
            return self._invia(404, {"errore": "pagina non trovata"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 1_000_000:
                return self._invia(400, {"errore": "richiesta vuota o troppo grande"})
            nuove = json.loads(self.rfile.read(n).decode("utf-8"))
            if not isinstance(nuove, dict):
                return self._invia(400, {"errore": "formato non valido"})
            diff = salva(nuove, self.client_address[0])
            return self._invia(200, {"ok": True, "modifiche": diff})
        except (Errore, json.JSONDecodeError, ValueError) as e:
            return self._invia(400, {"errore": str(e)})
        except RuntimeError as e:
            return self._invia(503, {"errore": str(e)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8081)
    ap.add_argument("--indirizzo", default="0.0.0.0")
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.indirizzo, a.porta), Gestore)
    print(f"SICIET CashFlow Aziendale su http://{a.indirizzo}:{a.porta}/")
    srv.serve_forever()


if __name__ == "__main__":
    main()
