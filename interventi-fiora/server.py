"""SICIET Interventi Fiora: ODL, consuntivi dal prezzario, allegati. Archivio in archivio.py.
Chi è lo dice solo l'HUB (intestazioni X-Hub-*, richieste che arrivano dal Mac mini stesso): senza HUB si può solo guardare."""
import json
import mimetypes
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

import sys
import threading
import time

import adf_sync
import archivio
import importazione
import rapportino

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "design"))
import posta  # noqa: E402

PERMESSI_HUB = QUI_HUB = Path(__file__).resolve().parent.parent / "hub-interno" / "permessi.json"

QUI = Path(__file__).resolve().parent
DESIGN = QUI.parent / "design"
AMMESSI = {"127.0.0.1", "10.10.60.14", "10.10.60.2"}      # Mac mini e PC di Simone: niente password, sola lettura senza HUB
PORTA = int(os.environ.get("PORTA_INTERVENTI", "8089"))
INCORPORABILI = {".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".txt"}

DESTINATARI_SCADENZE = ["simone.novelli@siciet.it"]            # sovrascrivibile in design/posta.local.json: interventi_destinatari


def avvisa_scadenze(invia=None):
    """Una mail per ogni intervento che diventa «urgente» (resta il 20% del tempo) e una quando risulta «scaduto». Mai più di una per livello."""
    invia = invia or posta.invia
    n = 0
    conf = posta.carica()
    dest = conf.get("interventi_destinatari") or DESTINATARI_SCADENZE
    for o, livello in archivio.scadenze_da_avvisare():
        s = o["scad"]
        quando = "SCADUTO" if livello == "scaduto" else "in scadenza"
        testo = "\n".join([f"ODL {o['odl']} ({o['commessa']}), {o['priorita']}: {quando}.", f"{o['comune']} - {o['impianto']}", f"{o['intervento']}", "",
                           f"Richiesta ricevuta il {o['ricevuto_il'] or 'n.d.'}; fine intervento entro il {s['scadenza']} ({s['testo']}).",
                           *( [f"Obiettivo di risoluzione: {s['obiettivo']}"] if s.get("obiettivo") else []), "",
                           "Se si supera l'ora di fine intervento si applicano le penali.", "Apri SICIET Interventi Fiora:", "https://hub.siciet.it:8450/"])
        ok, esito = invia("commesse", dest, f"Fiora {o['priorita']}: ODL {o['odl']} {quando}", testo, conf)
        if ok:
            archivio.avviso_inviato(o["id"], livello)
            n += 1
    return n


DESTINATARI_RICHIESTE = ["edoardo.baglioni@siciet.it", "giuseppe.pennisi@siciet.it", "matteo.corazzesi@siciet.it"]   # in design/posta.local.json: interventi_richieste_destinatari


def avvisa_richieste(nuove, invia=None):
    """Una mail per ogni richiesta arrivata dai clienti (pagina esterna): ODL «Da confermare apertura» da controllare."""
    invia = invia or posta.invia
    conf = posta.carica()
    dest = conf.get("interventi_richieste_destinatari") or DESTINATARI_RICHIESTE
    for n in nuove:
        r, o = n["richiesta"], n["odl"]
        dup = n["esito"] == "duplicato"
        riga = [f"Commessa {n['commessa']}: richiesta di intervento arrivata dalla pagina del cliente.", "",
                f"ODL: {r['odl']}    ODA: {r['oda']}", f"Data richiesta: {r['data']}    {r['fem']}", f"Comune: {r['comune']}", f"Impianto: {r['impianto']}",
                f"Coordinate: {r['coordinate']}", "", "Descrizione:", r["descrizione"], ""]
        if dup:
            riga += ["ATTENZIONE: esiste già un intervento con questo ODL e questo ODA: non ne è stato creato un secondo. Controlla se è una richiesta ripetuta.", ""]
        else:
            riga += ["L'intervento è stato creato in stato «Da confermare apertura»: controlla i dati e conferma l'apertura in SICIET Interventi Fiora.",
                     f"La scadenza {r['fem']} conta dall'arrivo della richiesta.", ""]
        riga += ["https://hub.siciet.it:8450/"]
        invia("commesse", dest, f"Fiora {n['commessa']}: richiesta {r['fem']} ODL {r['odl']}" + (" (già presente)" if dup else ""), "\n".join(riga), conf)


adf_sync.AVVISO_RICHIESTE = avvisa_richieste


def ciclo_scadenze(ogni=300):
    while True:
        try:
            avvisa_scadenze()
        except Exception as e:                                  # noqa: BLE001
            print("avvisi di scadenza non riusciti:", type(e).__name__, str(e)[:120], flush=True)
        time.sleep(ogni)


def consuntivo_pdf(odl_id):
    """PDF del consuntivo, reso dalla stessa pagina che si stampa. Serve Chromium (playwright): senza, None."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            pg = b.new_page()
            pg.goto(f"http://127.0.0.1:{PORTA}/consuntivo?id={odl_id}&stampa", wait_until="networkidle")
            pg.wait_for_selector("body.pronto", timeout=15000)
            return pg.pdf(format="A4", landscape=True, print_background=True, prefer_css_page_size=True)
        finally:
            b.close()


def amministratori():
    try:
        return {u.lower() for u in json.loads(PERMESSI_HUB.read_text())["amministratori"]}
    except (OSError, ValueError, KeyError):
        return set()


CAMPO_GET = re.compile(r"/(campo)?|/api/(io|commesse|campo/.*)|/design/.*")      # quello che un tecnico può aprire


class Gestore(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        print("%s - %s" % (self.client_address[0], fmt % a), flush=True)

    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8", extra=None):
        dati = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dati)

    def io(self):
        """ruolo: admin (amministratori dell'HUB), ufficio, campo (solo la pagina dei tecnici), ospite (senza HUB: sola lettura)."""
        nome = self.headers.get("X-Hub-Utente")
        if nome and self.client_address[0] == "127.0.0.1":
            login = unquote(self.headers.get("X-Hub-Login") or "")[:60].lower()
            ruolo = "admin" if login in amministratori() else archivio.ruolo_app(login)
            return dict(nome=unquote(nome)[:80], login=login, ruolo=ruolo)
        return dict(nome="", login="", ruolo="ospite")

    def _corpo(self, massimo=1_000_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > massimo:
            raise ValueError("richiesta troppo grande")
        return self.rfile.read(n)

    def _json(self):
        try:
            d = json.loads(self._corpo() or b"{}")
        except json.JSONDecodeError:
            raise ValueError("dati non validi")
        if not isinstance(d, dict):
            raise ValueError("dati non validi")
        return d

    def do_GET(self):
        if self.client_address[0] not in AMMESSI:
            return self._invia(403, {"error": "Non accessibile da questa postazione."})
        u = urlsplit(self.path)
        p, q = u.path, parse_qs(u.query)
        io = self.io()
        if p == "/":
            return self._invia(200, (QUI / "index.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/consuntivo":
            return self._invia(200, (QUI / "consuntivo.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/api/io":
            return self._invia(200, io)
        if io["ruolo"] == "campo" and not CAMPO_GET.fullmatch(p):
            return self._invia(403, {"error": "Questa pagina non è per i tecnici."})
        com = (q.get("c") or [None])[0]
        if p == "/campo":
            return self._invia(200, (QUI / "campo.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/impostazioni":
            if io["ruolo"] != "admin":
                return self._invia(403, {"error": "Le impostazioni sono per gli amministratori."})
            return self._invia(200, (QUI / "impostazioni.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/api/campo/odl":
            return self._invia(200, archivio.elenco_campo(com or archivio.COMMESSA))
        m = re.fullmatch(r"/api/campo/rapporti/(\d+)", p)
        if m:
            return self._invia(200, [dict(r, foto=[]) for r in archivio.rapporti_di(int(m[1]))][:5])
        if p == "/api/impostazioni":
            if io["ruolo"] != "admin":
                return self._invia(403, {"error": "Le impostazioni sono per gli amministratori."})
            return self._invia(200, dict(commesse=archivio.commesse(), utenti=archivio.utenti(), amministratori=sorted(amministratori())))
        if p == "/api/impostazioni/adf":
            if io["ruolo"] != "admin":
                return self._invia(403, {"error": "Le impostazioni sono per gli amministratori."})
            return self._invia(200, dict(configurato=bool(adf_sync.configurazione()), stato=adf_sync.STATO, utenti=archivio.utenti_adf()))
        if p == "/api/rapporti-nuovi":
            return self._invia(200, archivio.rapporti_nuovi(com))
        m = re.fullmatch(r"/api/odl/(\d+)/rapporti", p)
        if m:
            archivio.segna_letti(int(m[1])) if io["ruolo"] != "ospite" else None
            return self._invia(200, archivio.rapporti_di(int(m[1])))
        if p == "/api/commesse":
            return self._invia(200, archivio.commesse())
        if p == "/api/odl":
            return self._invia(200, archivio.elenco(commessa=com))
        if p == "/api/valori":                      # suggerimenti per i campi di testo: quello che c'è già scritto
            e = archivio.elenco(commessa=com)
            tec = sorted({x for o in e for x in (o["caposquadra"], o["secondo_tecnico"]) if x})
            return self._invia(200, dict(tecnici=tec, comuni=sorted({o["comune"] for o in e if o["comune"]}),
                                         interventi=sorted({o["intervento"] for o in e if o["intervento"]}),
                                         priorita=sorted({o["priorita"] for o in e if o["priorita"]})))
        m = re.fullmatch(r"/api/odl/(\d+)", p)
        if m:
            d = archivio.leggi(int(m[1]))
            return self._invia(200, d) if d else self._invia(404, {"error": "Intervento sconosciuto."})
        m = re.fullmatch(r"/api/odl/(\d+)/registro", p)
        if m:
            return self._invia(200, archivio.registro(int(m[1])))
        if p == "/api/prezzario":
            return self._invia(200, archivio.cerca_prezzario((q.get("q") or [""])[0][:80], (q.get("preferiti") or ["0"])[0] == "1",
                                                              min(int((q.get("n") or ["40"])[0]), 300),
                                                              commessa=com or archivio.COMMESSA))
        m = re.fullmatch(r"/api/allegato/(\d+)", p)
        if m:
            r = archivio.allegato(int(m[1]))
            if not r or not r[1].is_file():
                return self._invia(404, {"error": "Allegato non trovato."})
            a, f = r
            tipo = mimetypes.guess_type(a["nome"])[0] or "application/octet-stream"
            disp = "inline" if a["tipo"] in INCORPORABILI else "attachment"
            nome = a["nome"].encode("ascii", "ignore").decode() or "allegato"
            return self._invia(200, f.read_bytes(), tipo,
                               {"Content-Disposition": f"{disp}; filename=\"{nome}\"; filename*=UTF-8''{quote(a['nome'])}",
                                "Content-Security-Policy": "sandbox"})
        m = re.fullmatch(r"/api/rapporto/(\d+)\.pdf", p)
        if m:
            try:
                dati = rapportino.pdf(int(m[1]))
            except Exception as e:                  # noqa: BLE001
                print("ERRORE pdf rapporto", type(e).__name__, e, flush=True)
                dati = None
            if not dati:
                return self._invia(503, {"error": "Il PDF non è disponibile (rapporto sconosciuto o manca Chromium)."})
            return self._invia(200, dati, "application/pdf", {"Content-Disposition": f"inline; filename*=UTF-8''{quote(rapportino.nome_file(int(m[1])))}"})
        m = re.fullmatch(r"/api/consuntivo/(\d+)\.pdf", p)
        if m:
            d = archivio.leggi(int(m[1]))
            if not d:
                return self._invia(404, {"error": "Intervento sconosciuto."})
            try:
                dati = consuntivo_pdf(int(m[1]))
            except Exception as e:                  # noqa: BLE001
                print("ERRORE pdf", type(e).__name__, e, flush=True)
                dati = None
            if not dati:
                return self._invia(503, {"error": "Il PDF non è disponibile (manca Chromium)."})
            nome = f"Consuntivo {d['n_consuntivo'] or 'BOZZA'} - ODL {d['odl']}.pdf"
            return self._invia(200, dati, "application/pdf", {"Content-Disposition": f"inline; filename=\"{nome}\""})
        m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", p)
        if m and (DESIGN / m[1]).is_file():
            tipo = {"css": "text/css; charset=utf-8", "svg": "image/svg+xml", "png": "image/png"}[m[2]]
            return self._invia(200, (DESIGN / m[1]).read_bytes(), tipo)
        return self._invia(404, {"error": "Richiesta sconosciuta."})

    def _carica_excel(self, commessa, cosa, q, chi):
        """Prezzario o elenco ODL da un file Excel mandato dalla pagina Impostazioni (corpo grezzo)."""
        import tempfile
        if not any(c["codice"] == commessa for c in archivio.commesse()):
            raise ValueError("commessa sconosciuta")
        dati = self._corpo(40 * 1024 * 1024)
        if not dati.startswith(b"PK"):
            raise ValueError("serve un file Excel .xlsx")
        with tempfile.NamedTemporaryFile(suffix=".xlsx") as f:
            f.write(dati)
            f.flush()
            if cosa == "prezzario":
                try:
                    voci, pref = importazione.prezzario(f.name)
                except KeyError:
                    raise ValueError("nel file non trovo il foglio «TlcOC» con il prezzario")
                if not voci:
                    raise ValueError("il prezzario è vuoto")
                n = archivio.carica_prezzario(voci, (q.get("versione") or [""])[0][:60] or "caricato da impostazioni", commessa=commessa)
                for cod, _ in pref:
                    archivio.preferito(cod, True, chi, commessa=commessa)
                return dict(messaggio=f"Prezzario caricato: {n} voci, {len(pref)} preferiti.")
            voci = importazione.elenco(f.name)
            nuovi, gia = importazione.importa_elenco(archivio, voci, commessa)
            return dict(messaggio=f"{nuovi} interventi aggiunti, {gia} già presenti.")

    def _scrittura(self):
        io = self.io()
        if self.client_address[0] not in AMMESSI:
            self._invia(403, {"error": "Non accessibile da questa postazione."})
            return None
        if io["ruolo"] == "ospite":
            self._invia(403, {"error": "Per modificare apri la pagina da hub.siciet.it."})
            return None
        if io["ruolo"] == "campo" and not urlsplit(self.path).path.startswith("/api/campo/"):
            self._invia(403, {"error": "Non è consentito ai tecnici."})
            return None
        if urlsplit(self.path).path.startswith("/api/impostazioni") and io["ruolo"] != "admin":
            self._invia(403, {"error": "Le impostazioni sono per gli amministratori."})
            return None
        return io["nome"] or io["login"]

    def do_POST(self):
        chi = self._scrittura()
        if chi is None:
            return
        u = urlsplit(self.path)
        p, q = u.path, parse_qs(u.query)
        try:
            if p == "/api/odl":
                d = archivio.crea(self._json(), chi)
                archivio.copia_sicurezza()
                return self._invia(200, d)
            m = re.fullmatch(r"/api/odl/(\d+)/emetti", p)
            if m:
                d = archivio.emetti(int(m[1]), chi)
                archivio.copia_sicurezza()
                return self._invia(200, d)
            m = re.fullmatch(r"/api/odl/(\d+)/allegati", p)
            if m:
                nome = unquote((q.get("nome") or [""])[0])
                archivio.aggiungi_allegato(int(m[1]), nome, self._corpo(archivio.MAX_ALLEGATO + 1024), chi, (q.get("categoria") or [""])[0])
                return self._invia(200, archivio.leggi(int(m[1])))
            m = re.fullmatch(r"/api/rapporto/(\d+)/allega", p)
            if m:
                d = rapportino.dati(int(m[1]))
                if not d:
                    return self._invia(404, {"error": "Rapporto sconosciuto."})
                pdf = rapportino.pdf(int(m[1]))
                if not pdf:
                    return self._invia(503, {"error": "Il PDF non è disponibile (manca Chromium)."})
                archivio.aggiungi_allegato(d[1]["id"], rapportino.nome_file(int(m[1])), pdf, chi, "Relazione di lavoro")
                return self._invia(200, archivio.leggi(d[1]["id"]))
            if p == "/api/campo/rapporto":
                d = self._json()
                rid = archivio.nuovo_rapporto(int(d.get("odl_id") or 0), d, chi, self.io()["login"])
                return self._invia(200, {"id": rid})
            m = re.fullmatch(r"/api/campo/foto/(\d+)", p)
            if m:
                archivio.foto_rapporto(int(m[1]), unquote((q.get("nome") or [""])[0]), self._corpo(archivio.MAX_ALLEGATO + 1024), chi)
                return self._invia(200, {"ok": True})
            if p == "/api/impostazioni/commesse":
                d = self._json()
                archivio.salva_commessa(d.get("codice", ""), d.get("nome", ""), d.get("titolo", ""), chi, nuova=True)
                return self._invia(200, archivio.commesse())
            m = re.fullmatch(r"/api/impostazioni/commesse/(S\w+)/(prezzario|elenco)", p)
            if m:
                return self._invia(200, self._carica_excel(m[1], m[2], q, chi))
            if p == "/api/impostazioni/adf/utenti":
                d = self._json()
                u, pw = archivio.crea_utente_adf(d.get("login", ""), d.get("nome", ""), d.get("commesse") or [], chi)
                return self._invia(200, dict(utente=u, password=pw))
            m = re.fullmatch(r"/api/impostazioni/adf/utenti/([\w.\-]+)/password", p)
            if m:
                return self._invia(200, dict(password=archivio.modifica_utente_adf(m[1], chi, nuova_password=True)))
            if p == "/api/impostazioni/adf/sync":
                return self._invia(200, adf_sync.sincronizza())
            if p == "/api/impostazioni/utenti":
                d = self._json()
                return self._invia(200, archivio.imposta_utente(d.get("login", ""), d.get("nome", ""), d.get("ruolo"), chi))
            if p == "/api/preferito":
                d = self._json()
                archivio.preferito(str(d.get("codice", "")), bool(d.get("si", True)), chi, commessa=str(d.get("commessa") or archivio.COMMESSA))
                return self._invia(200, {"ok": True})
        except ValueError as e:
            return self._invia(400, {"error": str(e)})
        return self._invia(404, {"error": "Richiesta sconosciuta."})

    def do_PUT(self):
        chi = self._scrittura()
        if chi is None:
            return
        p = urlsplit(self.path).path
        try:
            m = re.fullmatch(r"/api/odl/(\d+)", p)
            if m:
                return self._invia(200, archivio.modifica(int(m[1]), self._json(), chi))
            m = re.fullmatch(r"/api/impostazioni/adf/utenti/([\w.\-]+)", p)
            if m:
                d = self._json()
                archivio.modifica_utente_adf(m[1], chi, nome=d.get("nome"), commesse=d.get("commesse"), attivo=d.get("attivo"))
                return self._invia(200, archivio.utenti_adf())
            m = re.fullmatch(r"/api/impostazioni/commesse/(S\w+)", p)
            if m:
                d = self._json()
                archivio.salva_commessa(m[1], d.get("nome", ""), d.get("titolo", ""), chi)
                return self._invia(200, archivio.commesse())
            m = re.fullmatch(r"/api/odl/(\d+)/righe", p)
            if m:
                d = self._json()
                if not isinstance(d.get("righe"), list) or not all(isinstance(r, dict) for r in d["righe"]):
                    raise ValueError("dati non validi")
                return self._invia(200, archivio.salva_righe(int(m[1]), d["righe"], chi))
        except ValueError as e:
            return self._invia(400, {"error": str(e)})
        return self._invia(404, {"error": "Richiesta sconosciuta."})

    def do_DELETE(self):
        chi = self._scrittura()
        if chi is None:
            return
        p = urlsplit(self.path).path
        try:
            m = re.fullmatch(r"/api/odl/(\d+)", p)
            if m:
                archivio.elimina(int(m[1]), chi)
                return self._invia(200, {"ok": True})
            m = re.fullmatch(r"/api/allegato/(\d+)", p)
            if m:
                r = archivio.allegato(int(m[1]))
                oid = r[0]["odl_id"] if r else None
                archivio.elimina_allegato(int(m[1]), chi)
                return self._invia(200, archivio.leggi(oid) if oid else {"ok": True})
        except ValueError as e:
            return self._invia(400, {"error": str(e)})
        return self._invia(404, {"error": "Richiesta sconosciuta."})


if __name__ == "__main__":
    archivio.copia_sicurezza()
    adf_sync.avvia()
    threading.Thread(target=ciclo_scadenze, daemon=True).start()
    print(f"Interventi Fiora su http://127.0.0.1:{PORTA}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORTA), Gestore).serve_forever()
