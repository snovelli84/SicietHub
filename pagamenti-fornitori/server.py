"""Server web locale di SICIET Pagamenti Fornitori (solo libreria standard di Python), porta 8082.

Pagine: /            elenco delle fatture fornitori da pagare, con filtri e dettaglio
API:    GET  /api/fatture                  ultima estrazione + soglia
        GET  /api/fattura/<documento_id>   testata e righe della fattura di acquisto (letta da Mago al momento)
        GET  /api/allegato/<allegato_id>   file dall'archivio documentale (solo allegati di acquisto, tramite la vista)
        GET  /api/impostazioni             POST /api/impostazioni (soglia; ogni modifica è registrata)
        POST /api/decisione                {fattura_id, commessa, esito, motivo, nota, identita}
        POST /api/amministrazione          {fattura_id, azione, nota, identita}
        Documenti dei subappaltatori (solo Amministrazione e Direzione):
        GET  /api/documenti/<fattura_id>   documenti del fornitore, stato di ogni tipo, registro   GET /api/documento/<id>  il file
        POST /api/documenti/carica?fattura_id=&tipo=&nome=&periodo=&emesso_il=&valido_fino=&nota=   (corpo = il file)
        POST /api/documenti/collega | /stato | /regime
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
from urllib.parse import parse_qs, quote, urlparse, unquote

from pagamenti import aziende
from pagamenti import decisioni as DEC
from pagamenti import documenti as DOC
from pagamenti import quartaevo as QTE
from pagamenti import contratti as CTR
from pagamenti import cassa as CASSA
from pagamenti import da_fare as DAFARE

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


def dati_quartaevo():
    """Documenti già presenti in Quartaevo (solo SICIET): {piva: {tipo: info}}."""
    return QTE.carica(RADICE / "data/quartaevo.json")["fornitori"] if aziende.corrente() == "siciet" else {}


def puo_documenti(richiesta):
    """Documenti dei subappaltatori: solo Amministrazione e Direzione (con l'HUB per gruppo o per nome; in prova, senza HUB, chi apre l'app)."""
    if solo_mie(richiesta):
        return False
    nome = chi_hub(richiesta)
    if not nome:
        return richiesta.headers.get("X-Hub-Utente") is None
    cfg = DEC.A["documenti_subappalto"]
    gruppi = set(unquote(richiesta.headers.get("X-Hub-Gruppi") or "").split(","))
    parole = lambda x: sorted(unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower().split())
    return bool(gruppi & set(cfg["gruppi"])) or any(parole(n) == parole(nome) for n in cfg["nomi"])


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

    def _da_fare(self):
        """Stesso conteggio della schermata di apertura: il capo conta le sue fatture, Amministrazione e Direzione tutte."""
        d = _json(aziende.percorso(F_FATT))
        if not d or aziende.corrente() != "siciet":
            return []
        fatt = d["fatture"]
        DEC.applica_riassegnazioni(fatt)
        valide = [DEC.SENZA_CAPO] + sorted({r for f in fatt for r in f["responsabili"]} - {DEC.SENZA_CAPO})
        mie = identita_hub(self, valide)
        if mie is None:                                      # non passa dall'HUB: nessuna identità
            return []
        capo = solo_mie(self)
        if capo and not mie:
            return []
        gruppi = set(unquote(self.headers.get("X-Hub-Gruppi") or "").split(","))
        amm = not capo and bool(gruppi & {"R_Amministrazione"})
        dec, soglia, azioni = DEC.attive(), float(impostazioni()["soglia_euro"]), DEC.ultime_azioni_amm()
        stati = {f["id"]: DEC.stato(f, dec, azioni, soglia) for f in fatt}
        return DAFARE.voci(fatt, soglia, stati, mie=set(mie) if capo else None, amministrazione=amm)

    def _permesso_al_capo(self, percorso):
        if percorso in ("/", "/index.html", "/api/fatture", "/api/hub/da-fare") or percorso.startswith("/design/"):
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
            if u.path == "/api/hub/da-fare":                  # voci «Da fare» per l'Area riservata (identità dall'HUB)
                return self._invia(200, dict(voci=self._da_fare()))
            if u.path == "/api/fatture":
                d = _json(aziende.percorso(F_FATT))
                if d is None:
                    return self._invia(503, {"errore": "Nessuna estrazione disponibile: eseguire `python -m pagamenti.mago`."})
                DEC.applica_riassegnazioni(d["fatture"])
                CASSA.applica(d["fatture"])
                imp = impostazioni(); d["impostazioni"] = imp
                dec, amm = DEC.attive(), DEC.ultime_azioni_amm()
                for f in d["fatture"]:
                    for q in f["commesse"]:
                        x = dec.get((f["id"], q["commessa"]))
                        q["decisione"] = {k: x[k] for k in ("esito", "motivo", "nota", "chi", "quando")} if x else None
                    f["stato"] = DEC.stato(f, dec, amm, float(imp["soglia_euro"]))
                    f["amministrazione"] = {k: amm[f["id"]][k] for k in ("azione", "nota", "chi", "quando")} if f["id"] in amm else None
                for fid, c in DOC.incasso_fatture(d["fatture"]).items():          # visibile anche al capo commessa
                    next(f for f in d["fatture"] if f["id"] == fid)["incasso"] = dict(cliente=c["cliente"], da_incassare=c["da_incassare"], sbloccata=c["sbloccata"],
                                                                                         nessuna_fattura=c.get("nessuna_fattura", False), commesse=c["commesse"], nota=c["nota"])
                if puo_documenti(self):
                    val = DOC.valuta_tutte(d["fatture"], {f["id"]: f["stato"] for f in d["fatture"]}, quartaevo=dati_quartaevo())
                    for f in d["fatture"]:
                        f["documenti"] = val.get(f["id"])
                    d["documenti_abilitato"] = True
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
            if u.path == "/api/contratti" or u.path == "/api/contratto":
                if not puo_documenti(self):
                    return self._invia(403, {"errore": "riservato ad Amministrazione e Direzione"})
                if u.path == "/api/contratti":
                    return self._invia(200, CTR.carica() if aziende.corrente() == "siciet" else dict(disponibile=False, contratti=[]))
                p = CTR.percorso_file(unquote((parse_qs(u.query).get("f") or [""])[0]))
                if not p:
                    return self._invia(404, {"errore": "file non trovato"})
                modo = "inline" if p.suffix.lower() == ".pdf" else "attachment"
                return self._invia(200, p.read_bytes(), TIPI_FILE.get(p.suffix.lower(), "application/octet-stream"),
                                   {"Content-Disposition": f"{modo}; filename*=UTF-8''{quote(p.name)}"})
            if u.path == "/api/fornitori-cerca":
                if not puo_documenti(self):
                    return self._invia(403, {"errore": "riservato ad Amministrazione e Direzione"})
                from pagamenti import mago
                return self._invia(200, mago.cerca_fornitori((parse_qs(u.query).get("q") or [""])[0]))
            if u.path == "/api/fornitori-documenti" or u.path.startswith("/api/fornitore-documenti/"):
                if not puo_documenti(self):
                    return self._invia(403, {"errore": "riservato ad Amministrazione e Direzione"})
                if u.path == "/api/fornitori-documenti":
                    fatt = DEC.applica_riassegnazioni((_json(aziende.percorso(F_FATT)) or {}).get("fatture", []))
                    dc, orfani = {}, []
                    if aziende.corrente() == "siciet":
                        try:
                            from pagamenti import mago
                            dc, orfani = CTR.fornitori_con_contratto(mago.anagrafica_fornitori())
                            dc = {p: v for p, v in dc.items() if p not in DOC.CFG["piva_escluse"]}
                        except Exception:                      # noqa: BLE001 - Mago o disco spenti: l'elenco resta quello delle fatture
                            pass
                    return self._invia(200, dict(fornitori=DOC.scheda_fornitori(fatt, dati_quartaevo(), da_contratto=dc), tipi=DOC.CFG["tipi_documento"],
                                                 contratti_senza_fornitore=orfani, validita_mesi=CTR.CFG.get("validita_mesi", 24)))
                piva = re.sub(r"\W", "", unquote(u.path.rsplit("/", 1)[1])).upper()
                s = DOC.storico_fornitore(piva, dati_quartaevo())
                fatt = DEC.applica_riassegnazioni((_json(aziende.percorso(F_FATT)) or {}).get("fatture", []))
                mie = [x for x in fatt if x.get("fornitore_piva") == piva]
                s["fornitore"] = s["fornitore"] or (mie[0]["fornitore"] if mie else piva)
                cd = CTR.carica() if aziende.corrente() == "siciet" else dict(disponibile=False, contratti=[])
                elenco = [dict(c, valido=CTR.valido(c)) for c in CTR.per_fornitore(s["fornitore"], cd)] if cd["disponibile"] else []
                s["contratti"] = dict(disponibile=cd["disponibile"], motivo=cd.get("motivo"), elenco=elenco)
                try:
                    from pagamenti import mago
                    s["ordini"], s["contratti"]["ordini_non_fatturati"] = CTR.abbina_ordini(mago.ordini_fornitore(piva), elenco)
                except Exception as e:                        # noqa: BLE001 - Mago spento: la scheda si apre lo stesso
                    s["ordini"], s["ordini_errore"] = [], f"{type(e).__name__}"
                s["fatture"] = [dict(id=x["id"], numero=x["numero"], data=x["data"], scadenza=x["scadenza"], da_pagare=x["da_pagare"],
                                     commesse=[q["commessa"] for q in x.get("commesse") or []], soggetta=DOC.soggetta(x, DOC.regimi()),
                                     semaforo=((self._valuta(x) or {}).get("semaforo"))) for x in mie]
                for fa, x in zip(s["fatture"], mie):
                    fa["contratto"] = CTR.contratto_fattura(x, elenco) if cd["disponibile"] else None
                    if fa["contratto"]:
                        fa["contratto"]["contratti"] = [c["id"] for c in fa["contratto"]["contratti"]]
                return self._invia(200, s)
            m = re.fullmatch(r"/api/(documenti|documento)/(\d{1,10})", u.path)
            if m:
                if not puo_documenti(self):
                    return self._invia(403, {"errore": "riservato ad Amministrazione e Direzione"})
                if m[1] == "documento":
                    a = DOC.contenuto(int(m[2]))
                    if not a:
                        return self._invia(404, {"errore": "documento non trovato"})
                    modo = "inline" if a["estensione"] in (".pdf", ".png", ".jpg", ".jpeg") else "attachment"
                    nome = re.sub(r"[^\w.\- ]", "_", a["nome"])[:120] or "documento"
                    return self._invia(200, a["contenuto"], TIPI_FILE.get(a["estensione"], "application/octet-stream"),
                                       {"Content-Disposition": f"{modo}; filename*=UTF-8''{quote(nome)}"})
                f = self._fattura_per_documenti(int(m[2]))
                if not f:
                    return self._invia(404, {"errore": "fattura non trovata (forse già pagata)"})
                piva = f.get("fornitore_piva") or ""
                coll = DOC.collegamenti(piva or None).get(f["id"], set())
                docs = [dict(DOC._pubblico(x, coll)) for x in DOC.documenti_fornitore(piva)] if piva else []
                reg = DOC.regimi()
                cf = None
                if aziende.corrente() == "siciet" and piva:
                    cd = CTR.carica()
                    if cd["disponibile"]:
                        cf = CTR.contratto_fattura(f, CTR.per_fornitore(f["fornitore"], cd))
                from pagamenti import mago as _mago
                return self._invia(200, dict(fattura_id=f["id"], piva=piva, email_fornitore=_mago.email_fornitore(piva) if piva else "",
                                             contratto_fattura=cf, soggetta=DOC.soggetta(f, reg), valutazione=self._valuta(f),
                                             documenti=docs, personale=DOC.personale(f["id"]), commesse=[q["commessa"] for q in f.get("commesse") or []], regime=reg.get(piva), tipi=DOC.CFG["tipi_documento"],
                                             registro=DOC.registro(piva=piva or None, n=40) if piva else []))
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

    def _fattura_per_documenti(self, fid):
        fatt = DEC.applica_riassegnazioni((_json(aziende.percorso(F_FATT)) or {}).get("fatture", []))
        return next((x for x in fatt if x["id"] == fid), None)

    def _valuta(self, f):
        dec, amm = DEC.attive(), DEC.ultime_azioni_amm()
        st = DEC.stato(f, dec, amm, float(impostazioni()["soglia_euro"]))
        return DOC.valuta_tutte([f], {f["id"]: st}, quartaevo=dati_quartaevo()).get(f["id"])

    def _chi_documenti(self, d=None):
        return chi_hub(self) or str((d or {}).get("identita") or "Amministrazione")[:60]

    def _post_documenti(self, p):
        """-> True se la richiesta era dei documenti (e ha già risposto)."""
        if not p.startswith("/api/documenti/"):
            return False
        try:
            if not puo_documenti(self):
                raise PermissionError("riservato ad Amministrazione e Direzione")
            post = self.client_address[0]
            if p == "/api/documenti/carica":
                q = parse_qs(urlparse(self.path).query)
                g = lambda k: (q.get(k) or [""])[0]
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > DOC.MAX_BYTE:
                    raise ValueError("file vuoto o più grande di 25 MB")
                corpo = self.rfile.read(n)
                if g("piva"):                                       # dalla scheda del fornitore: nessuna fattura da collegare
                    piva = re.sub(r"\W", "", g("piva")).upper()
                    f = dict(id=0, fornitore_piva=piva, fornitore=unquote(g("fornitore")) or None)
                else:
                    f = self._fattura_per_documenti(int(g("fattura_id") or 0))
                if not f:
                    raise ValueError("fattura non trovata (forse già pagata)")
                did = DOC.carica(f, g("tipo"), unquote(g("nome")) or "documento", corpo, g("periodo") or None, g("emesso_il") or None,
                                 g("valido_fino") or None, g("nota"), self._chi_documenti(), post)
                return self._invia(200, {"ok": True, "id": did}) or True
            d = self._corpo()
            if p == "/api/documenti/regime":
                if d.get("piva"):                                   # dalla pagina Fornitori (anche un fornitore nuovo, senza fatture)
                    f = dict(fornitore_piva=re.sub(r"\W", "", str(d["piva"])).upper(), fornitore=str(d.get("nome") or "")[:120])
                else:
                    f = self._fattura_per_documenti(int(d.get("fattura_id") or 0))
                if not f or not f.get("fornitore_piva"):
                    raise ValueError("fattura o partita IVA non trovata")
                sog = d.get("soggetto")
                DOC.imposta_regime(f["fornitore_piva"], None if sog is None else bool(sog), d.get("extra") or [], d.get("nota"), self._chi_documenti(d), post,
                                   nome=f.get("fornitore"))
            elif p == "/api/documenti/incasso":                       # condizione «si paga dopo l'incasso dal cliente» per un fornitore
                piva = re.sub(r"\W", "", str(d.get("piva") or "")).upper()
                if not piva:
                    f = self._fattura_per_documenti(int(d.get("fattura_id") or 0))
                    piva = (f or {}).get("fornitore_piva") or ""
                if not piva:
                    raise ValueError("fattura o partita IVA non trovata")
                DOC.imposta_incasso(piva, d.get("cliente"), d.get("nota"), self._chi_documenti(d), post, nome=str(d.get("nome") or "")[:120] or None)
            elif p == "/api/documenti/sblocca-incasso":
                f = self._fattura_per_documenti(int(d.get("fattura_id") or 0))
                if not f:
                    raise ValueError("fattura non trovata")
                DOC.sblocca_incasso(f["id"], bool(d.get("sblocca")), d.get("motivo"), self._chi_documenti(d), post)
            elif p == "/api/documenti/collega":
                f = self._fattura_per_documenti(int(d.get("fattura_id") or 0))
                if not f:
                    raise ValueError("fattura non trovata")
                DOC.collega(f, int(d.get("doc_id") or 0), bool(d.get("collega")), self._chi_documenti(d), post)
            elif p in ("/api/documenti/personale", "/api/documenti/personale-togli"):
                f = self._fattura_per_documenti(int(d.get("fattura_id") or 0))
                if not f:
                    raise ValueError("fattura non trovata")
                if p.endswith("togli"):
                    DOC.personale_togli(f, int(d.get("id") or 0), self._chi_documenti(d), post)
                else:
                    DOC.personale_aggiungi(f, d.get("commessa"), re.split(r"[\n;]+", str(d.get("nomi") or "")), self._chi_documenti(d), post)
            elif p == "/api/documenti/stato":
                DOC.imposta_stato(int(d.get("doc_id") or 0), d.get("stato"), d.get("motivo"), self._chi_documenti(d), post)
            else:
                return self._invia(404, {"errore": "pagina non trovata"}) or True
            return self._invia(200, {"ok": True}) or True
        except PermissionError as e:
            return self._invia(403, {"errore": str(e)}) or True
        except (ValueError, TypeError, json.JSONDecodeError) as e:
            return self._invia(400, {"errore": str(e)}) or True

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
        if self._post_documenti(p):
            return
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
