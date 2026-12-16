"""Apertura commesse partendo da Mago. Salva le schede nell'archivio locale (archivio.py); cartelle e gruppi li crea, più avanti, lo script del server."""
import json
import re
import sys
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

QUI = Path(__file__).resolve().parent
DESIGN = QUI.parent / "design"
sys.path.append(str(QUI.parent / "pagamenti-fornitori"))
from pagamenti import mago                      # noqa: E402  (collegamento in sola lettura)
import dominio                                  # noqa: E402
import archivio                                 # noqa: E402
import avvisi                                   # noqa: E402
import richieste                                # noqa: E402
import hmac                                     # noqa: E402
import os                                       # noqa: E402
import subprocess                               # noqa: E402
import threading                                # noqa: E402
from urllib.parse import parse_qs, quote, unquote, urlsplit   # noqa: E402

AMMESSI = {"127.0.0.1", "10.10.60.14", "10.10.60.2"}   # Mac mini e PC di Simone: niente password
SQL = """select j.Job, j.Description, c.CompanyName, j.GroupCode, j.TBCreated, j.Customer
from SICIET_M4.dbo.MA_Jobs j
left join SICIET_M4.dbo.MA_CustSupp c on c.CustSupp = j.Customer and c.CustSuppType = 3211264
where j.Job like 'S[0-9][0-9][0-9][0-9]%' and (j.TBCreated >= dateadd(day, -60, getdate())
  or j.Job in (select left(v.Job, 5) from SICIET_M4.dbo.MA_Jobs v      -- madri delle varianti recenti, anche se vecchie
               where v.Job like 'S[0-9][0-9][0-9][0-9]_%' and v.TBCreated >= dateadd(day, -60, getdate())))
order by j.TBCreated desc"""
SQL_OFFERTE = """select j.Job, q.JobQuotationNo, q.JobQuotationId, q.CreationDate
from SICIET_M4.dbo.MA_Jobs j
join SICIET_M4.dbo.MA_CrossReferences x on x.DerivedDocType = 27066672 and x.DerivedDocID = j.IM_JobId and x.OriginDocType = 27066671
join SICIET_M4.dbo.IM_JobQuotations q on q.JobQuotationId = x.OriginDocID
where j.Job like 'S[0-9][0-9][0-9][0-9]%' and j.TBCreated >= dateadd(day, -60, getdate())"""
# revisioni dell'offerta: nei riferimenti incrociati una revisione deriva dalla precedente (tipo offerta -> tipo offerta)
SQL_REVISIONI = """select distinct x.DerivedDocID, x.OriginDocID from SICIET_M4.dbo.MA_CrossReferences x
where x.OriginDocType = 27066671 and x.DerivedDocType = 27066671"""
_cache = [0.0, [], {}]
# nomi da Mago: chi ha fatto rapportini negli ultimi 6 mesi, e il responsabile scritto sulla commessa
SQL_NOMI = """select Employee, max(Name), max(case when TBCreated >= dateadd(day, -180, getdate()) then 1 else 0 end)
from SICIET_M4.dbo.IM_WorkingReportsDetails group by Employee"""
SQL_CAPI = """select m.Job, m.Manager, j.TBCreated from SICIET_M4.dbo.IM_JobsSummary m
join SICIET_M4.dbo.MA_Jobs j on j.Job = m.Job where m.Manager <> ''"""
CODICI = json.loads((QUI.parent / "dashboard-commesse/config/soglie.json").read_text(encoding="utf-8"))


def leggi_nomi(k, righe):
    def codici(d):                      # la mappa codice -> nome della dashboard, ovunque stia nel file
        if isinstance(d, dict):
            if isinstance(d.get("responsabili"), dict):
                return d["responsabili"]
            return next((x for v in d.values() if (x := codici(v))), {})
        return {}
    k.execute(SQL_NOMI)
    nomi, attivi = {}, set()
    for cod, nome, recente in k.fetchall():
        nome = " ".join((nome or "").split()).upper()
        if nome:
            nomi[str(cod).strip()] = nome
            if recente:
                attivi.add(nome)
    nomi.update(codici(CODICI))
    k.execute(SQL_CAPI)
    capo, capi = {}, set()
    limite = datetime.now().year - 2
    for job, cod, creata in k.fetchall():
        nome = nomi.get(str(cod).strip())
        if nome:
            capo[job.strip()] = nome
            if creata.year >= limite:
                capi.add(nome)
    for r in righe:
        r["capo"] = capo.get(r["codice"], "")
    return sorted(attivi | capi), sorted(capi)


def dal_dominio(righe, persone, capi):
    """Nomi e capi dal dominio; se non risponde restano quelli di Mago."""
    try:
        tutte, capi_ad = dominio.persone()
    except Exception as e:                              # noqa: BLE001
        print("ERRORE dominio", type(e).__name__, e)
        return dict(persone=persone, capi=capi, fonte="Mago (il dominio non risponde)")
    per_chiave = {dominio.chiave(n): n for n in tutte}
    for r in righe:                                     # il capo scritto in Mago, col nome come nel dominio
        r["capo"] = per_chiave.get(dominio.chiave(r["capo"]), r["capo"])
    return dict(persone=tutte, capi=capi_ad, fonte="dominio")


def commesse():
    if time.time() - _cache[0] > 120:
        c = mago.connetti()
        try:
            k = c.cursor()
            k.execute(SQL)
            righe = []
            for job, descr, cliente, gruppo, creata, cod_cliente in k.fetchall():
                job = job.strip()
                m = re.fullmatch(r"S(\d{4})([A-Z]{0,4}\d{0,3})", job)
                if m:
                    righe.append(dict(codice=job, numero=m[1], variante=m[2], descrizione=" ".join((descr or "").split()),
                                      cliente=(cliente or "").strip(), cod_cliente=(cod_cliente or "").strip(), gruppo=(gruppo or "").strip(),
                                      creata=creata.strftime("%Y-%m-%d"), recente=(datetime.now() - creata).days < 60))
            try:                                # offerta collegata in Mago (riferimenti incrociati); senza permesso o senza dato resta vuota
                k.execute(SQL_REVISIONI)
                prec = {a: b for a, b in k.fetchall()}
                k.execute(SQL_OFFERTE)
                offerte = {}
                for job, num, qid, data in k.fetchall():
                    rev, x = 0, qid
                    while x in prec and rev < 20:
                        x, rev = prec[x], rev + 1
                    offerte[job.strip()] = dict(numero=(num or "").strip(), data=data.strftime("%Y-%m-%d") if data else "", rev=rev)
                for r in righe:
                    r["offerta"] = offerte.get(r["codice"])
            except Exception as e:              # noqa: BLE001
                print("offerte non lette:", type(e).__name__)
            persone, capi = leggi_nomi(k, righe)
        finally:
            c.close()
        _cache[:] = [time.time(), righe, dal_dominio(righe, persone, capi)]
    return _cache[1]


def chiave_script():
    """Chiave con cui lo script del server legge le richieste. Se non è impostata, quelle rotte restano chiuse."""
    k = os.environ.get("SICIET_APERTURA_CHIAVE")
    if not k:
        r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "siciet-apertura-chiave", "-w"], capture_output=True, text=True)
        k = r.stdout.strip() if r.returncode == 0 else ""
    return k


def verbale_pdf(codice):
    """PDF del verbale, reso dalla stessa pagina che si stampa. Serve Chromium (playwright): senza, None."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            pg = b.new_page()
            pg.goto(f"http://127.0.0.1:{os.environ.get('PORTA_APERTURA', '8087')}/verbale?c={codice}&anteprima", wait_until="networkidle")
            return pg.pdf(format="A4", print_background=True, prefer_css_page_size=True)
        finally:
            b.close()


def stessa_persona(a, b):
    return bool(a) and bool(b) and dominio.chiave(a) == dominio.chiave(b)


SQL_FATTURE_COMMESSA = """select h.DocNo, h.DocumentDate, sum(d.TaxableAmount)
from SICIET_M4.dbo.MA_SaleDocDetail d join SICIET_M4.dbo.MA_SaleDoc h on h.SaleDocId = d.SaleDocId
where d.Job like ? and h.DocumentType in (3407874, 3407883, 3407889) and h.TBCreated >= ?
group by h.DocNo, h.DocumentDate, h.TBCreated order by h.TBCreated"""


def controlla_richieste_fatturare():
    """Guarda in Mago se le fatture richieste sono state emesse; le richieste corrispondenti si chiudono e il capo riceve la mail."""
    c = mago.connetti()
    try:
        k = c.cursor()

        def fatture_dopo(commessa, da):
            k.execute(SQL_FATTURE_COMMESSA, commessa + "%", da.replace("T", " "))
            return [(str(n).strip(), d.strftime("%Y-%m-%d"), float(t or 0)) for n, d, t in k.fetchall()]
        chiuse = richieste.controlla_fatture(fatture_dopo)
    finally:
        c.close()
    for rid, r in chiuse:
        with archivio._db(None) as a:
            archivio._evento(a, "sistema", None, "richiesta_fatturare_evasa", f"#{rid} {r['esito']}")
        dest, ogg, testo = richieste.mail_esito(r)
        riep = avvisi.spedisci(([dest], ogg, testo, "<p>" + testo.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>") + "</p>", []), dominio.mail_persona)
        with archivio._db(None) as a:
            archivio._evento(a, "sistema", None, f"mail esito richiesta #{rid}", riep[:500])
    return len(chiuse)


def ciclo_richieste(ogni=600):
    while True:
        try:
            controlla_richieste_fatturare()
        except Exception as e:                          # noqa: BLE001  (Mago non raggiungibile: si riprova al giro dopo)
            print("richieste a fatturare: controllo non riuscito", type(e).__name__, str(e)[:120])
        time.sleep(ogni)


class Gestore(BaseHTTPRequestHandler):
    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8"):
        dati = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dati)

    def io(self):
        """Chi è: lo dice solo l'HUB (richiesta dal Mac mini con le sue intestazioni). Senza HUB si può solo guardare."""
        nome = self.headers.get("X-Hub-Utente")
        if nome and self.client_address[0] == "127.0.0.1":
            return dict(nome=unquote(nome)[:80], login=unquote(self.headers.get("X-Hub-Login") or "")[:60],
                        ruolo="capo" if self.headers.get("X-Hub-Solo-Mie") == "1" else "amm",
                        admin=self.headers.get("X-Hub-Admin") == "1")        # amministratore dell'HUB: vede sempre tutto
        return dict(nome="", login="", ruolo="ospite")

    def _mie(self, io, r):
        """Una commessa è del capo se il capo scritto in Mago o nella scheda è lui."""
        s = archivio.leggi(r["codice"])
        return stessa_persona(io["nome"], r["capo"]) or bool(s and stessa_persona(io["nome"], s["dati"].get("capo")))

    def do_GET(self):
        p = self.path.split("?")[0]
        if p.startswith("/api/richieste") or p.startswith("/api/verbale/") or (p.startswith("/api/allegato/") and self.headers.get("X-Chiave")):
            return self._script("GET", p)
        if self.client_address[0] not in AMMESSI:
            return self._invia(403, {"error": "Non accessibile da questa postazione."})
        io = self.io()
        if p == "/":
            return self._invia(200, (QUI / "index.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/richieste":
            return self._invia(200, (QUI / "richieste.html").read_bytes(), "text/html; charset=utf-8")
        if p.startswith("/api/rc/"):
            return self._rc_get(io, p)
        if p == "/verbale":
            return self._invia(200, (QUI / "verbale.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/verbale.pdf":
            return self._invia(200, (QUI / "esempi/verbale-proposta.pdf").read_bytes(), "application/pdf")
        if p in ("/Verbale-apertura-commessa.docx", "/Verbale-prova-S2056.docx"):
            return self._invia(200, (QUI / "esempi" / p[1:]).read_bytes(),
                               "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        if p == "/api/io":
            return self._invia(200, io)
        if p == "/api/persone":
            try:
                commesse()
                return self._invia(200, _cache[2])
            except Exception as e:                  # noqa: BLE001
                print("ERRORE Mago", type(e).__name__, e)
                return self._invia(502, {"error": "Mago non risponde."})
        if p == "/api/commesse":
            try:
                righe = commesse()
            except Exception as e:                  # noqa: BLE001
                print("ERRORE Mago", type(e).__name__, e)
                return self._invia(502, {"error": "Mago non risponde."})
            try:                                    # già gestite: nel dominio esistono già i gruppi CMnnnn_* del vecchio sistema
                gestite = set(dominio.team_commesse())
            except Exception:                       # noqa: BLE001
                gestite = set()
            righe = [dict(r, ad=r["numero"] in gestite) for r in righe]
            if io["ruolo"] == "capo":               # un capo vede solo le sue commesse (e le loro varianti)
                mie = {r["numero"] for r in righe if self._mie(io, r) and not r["variante"]}
                righe = [r for r in righe if r["numero"] in mie]
            return self._invia(200, righe)
        m = re.fullmatch(r"/api/allegati/(S\d{4}[A-Z]{0,4}\d{0,3})", p)
        if m:
            if io["ruolo"] == "capo" and not self._autorizza_capo(io, m[1]):
                return self._invia(403, {"error": "Non è una tua commessa."})
            return self._invia(200, archivio.allegati_di(m[1]))
        m = re.fullmatch(r"/api/allegato/(\d+)", p)
        if m:
            r = archivio.allegato(int(m[1]))
            if not r or not r[1].is_file():
                return self._invia(404, {"error": "Documento non trovato."})
            if io["ruolo"] == "capo" and not self._autorizza_capo(io, r[0]["codice"]):
                return self._invia(403, {"error": "Non è una tua commessa."})
            return self._download(*r)
        if p == "/api/schede":
            stati = {s["codice"]: {k: s[k] for k in ("stato", "rev", "team_rev", "esito", "aperta_il", "aggiornata_il")} for s in archivio.elenco()}
            return self._invia(200, stati)
        m = re.fullmatch(r"/api/scheda/(S\d{4}[A-Z]{0,4}\d{0,3})", p)
        if m:
            if io["ruolo"] == "capo" and not self._autorizza_capo(io, m[1]):
                return self._invia(403, {"error": "Non è una tua commessa."})
            sc = archivio.leggi(m[1]) or dict(codice=m[1], dati=dict(archivio.PREDEFINITA), stato="bozza", rev=0, team_rev=0, esito="")
            try:                                    # ragione sociale completa e codice cliente: sempre da Mago, mai dal nome corto della cartella
                mg = next((x for x in commesse() if x["codice"] == m[1]), None)
            except Exception:                       # noqa: BLE001
                mg = None
            return self._invia(200, dict(sc, mago=dict(ragione=mg["cliente"], codice_cliente=mg["cod_cliente"]) if mg else None))
        if p == "/api/registro" and io["ruolo"] == "amm":
            q = re.search(r"[?&]c=(S\d{4}[A-Z]{0,4}\d{0,3})", self.path)
            return self._invia(200, archivio.registro(q[1] if q else None))
        m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", p)
        if m and (DESIGN / m[1]).is_file():
            tipo = {"css": "text/css; charset=utf-8", "svg": "image/svg+xml", "png": "image/png"}[m[2]]
            return self._invia(200, (DESIGN / m[1]).read_bytes(), tipo)
        return self._invia(404, {"error": "Richiesta sconosciuta."})

    def _download(self, a, f):
        nome = a["nome"].encode("ascii", "ignore").decode() or "documento"
        dati = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Content-Disposition", f"attachment; filename=\"{nome}\"; filename*=UTF-8''{quote(a['nome'])}")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dati)

    def _autorizza_capo(self, io, codice):
        try:
            righe = commesse()
        except Exception:                           # noqa: BLE001
            return False
        numero = re.match(r"S(\d{4})", codice)[1]
        return any(r["numero"] == numero and not r["variante"] and self._mie(io, r) for r in righe)

    def _corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            raise ValueError("richiesta troppo grande")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_PUT(self):
        return self._scrivi()

    def do_POST(self):
        p = self.path.split("?")[0]
        if p.startswith(("/api/esito/", "/api/esito-cloud/", "/api/esito-team/", "/api/esito-adozione/", "/api/allegato-ok/")):
            return self._script("POST", p)
        return self._scrivi()

    def do_DELETE(self):
        return self._scrivi()

    def _scrivi(self):
        io = self.io()
        if io["ruolo"] == "ospite":
            return self._invia(403, {"error": "Per modificare apri la pagina da hub.siciet.it."})
        p = self.path.split("?")[0]
        if p.startswith("/api/allegati/") or p.startswith("/api/allegato/"):
            return self._allegati(io, p)
        if p.startswith("/api/rc/"):
            return self._rc_scrivi(io, p)
        m = re.fullmatch(r"/api/(scheda|apri|gia|adotta)/(S\d{4}[A-Z]{0,4}\d{0,3})", p)
        if not m:
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        cod = m[2]
        amm = io["ruolo"] == "amm"
        if not amm and not self._autorizza_capo(io, cod):
            return self._invia(403, {"error": "Non è una tua commessa."})
        try:
            if m[1] == "scheda":
                prima = archivio.leggi(cod)
                s = archivio.salva(cod, self._corpo(), io["nome"] or io["login"], amm)
                archivio.copia_sicurezza()
                if prima and prima["stato"] == "creata" and s["team_rev"] != prima["team_rev"]:
                    gia = {x["p"] for x in prima["dati"].get("team", [])}
                    nuovi = [x for x in s["dati"].get("team", []) if x["p"] not in gia]
                    if nuovi:
                        self._avvisa_team(cod, nuovi, s["esito"])
                return self._invia(200, s)
            if not amm:
                return self._invia(403, {"error": "L'apertura la richiede l'Amministrazione."})
            if m[1] == "adotta":
                try:
                    t = dominio.team_commesse().get(str(int(cod[1:])), {})
                except Exception:                   # noqa: BLE001
                    return self._invia(502, {"error": "Il dominio non risponde: riprova tra poco."})
                if not (t.get("capo") or t.get("rw") or t.get("r")):
                    return self._invia(400, {"error": "Nel dominio non ci sono gruppi CM%s_*: non è una commessa del vecchio sistema." % int(cod[1:])})
                team = [dict(p=n, a="RW", eco=n in t["eco"]) for n in t["rw"]] + [dict(p=n, a="R", eco=n in t["eco"]) for n in t["r"] if n not in t["rw"]]
                team = [x for x in team if x["p"] not in t["capo"]]
                return self._invia(200, archivio.adotta(cod, io["nome"] or io["login"], (t["capo"] or [""])[0], team))
            if m[1] == "gia":
                return self._invia(200, archivio.segna_gia_aperta(cod, bool(self._corpo().get("si", True)), io["nome"] or io["login"]))
            variante = re.match(r"S\d{4}(.*)", cod)[1]
            riga = ""
            if variante:                            # riga per il verbale della madre: «codice descrizione», come proposta da Mago
                r = next((x for x in _cache[1] if x["codice"] == cod), None)
                riga = f"{cod} {r['descrizione']}".strip() if r else cod
            prima = archivio.leggi(cod)
            ris = archivio.apri(cod, variante, io["nome"] or io["login"], riga=riga)
            if prima and prima["stato"] == "creata" and ris["rev"] > prima["rev"] and not variante:
                self._avvisa_revisione(cod, ris["rev"])
            return self._invia(200, ris)
        except ValueError as e:
            return self._invia(400, {"error": str(e)})

    # ---------- richieste dei capi (apertura nuova commessa, comunicazione a fatturare) ----------
    def _mie_commesse(self, io):
        """Commesse aperte dalla dashboard con ordine/fatturato/residuo: le sue (capo) o tutte (Amministrazione)."""
        try:
            d = json.loads((QUI.parent / "dashboard-commesse/data/commesse.json").read_text(encoding="utf-8"))["commesse"]
        except (OSError, ValueError, KeyError):
            return []
        out = []
        for c in d:
            if c.get("stato") == "Chiusa":
                continue
            if io["ruolo"] != "amm" and not any(stessa_persona(io["nome"], x) for x in (c.get("capi") or [c.get("capo")])):
                continue
            out.append({k: c.get(k) for k in ("codice", "descrizione", "cliente", "capo", "ordine", "fatturato", "residuo")})
        return sorted(out, key=lambda x: x["codice"], reverse=True)

    def _rc_get(self, io, p):
        if io["ruolo"] == "ospite":
            return self._invia(403, {"error": "Apri la pagina da hub.siciet.it."})
        if p == "/api/rc/conteggi":
            return self._invia(200, richieste.conteggi() if io["ruolo"] == "amm" else {})
        if p == "/api/rc/commesse":
            return self._invia(200, self._mie_commesse(io))
        m = re.fullmatch(r"/api/rc/allegato/(\d+)", p)
        if m:
            x = richieste.allegato(int(m[1]))
            if not x or not x[1].exists():
                return self._invia(404, {"error": "Documento non trovato."})
            r = x[2]
            if io["ruolo"] != "amm" and not (stessa_persona(io["nome"], r["capo"]) or stessa_persona(io["nome"], r["creata_da"])):
                return self._invia(403, {"error": "Non è una tua richiesta."})
            return self._download(dict(nome=x[0]["nome"]), x[1])
        m = re.fullmatch(r"/api/rc/da-importare/(S\d{4})", p)
        if m:
            if io["ruolo"] != "amm":
                return self._invia(403, {"error": "Solo l'Amministrazione."})
            return self._invia(200, richieste.da_importare(m[1]))
        m = re.fullmatch(r"/api/rc/(apertura|fatturare)", p)
        if not m:
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        mie = None if io["ruolo"] == "amm" else io["nome"]
        return self._invia(200, {"ruolo": io["ruolo"], "nome": io["nome"], "richieste": richieste.elenco(m[1], mie, stessa_persona)})

    def _rc_mail(self, mail):
        """(destinatari, oggetto, testo) -> riepilogo; mai bloccante."""
        try:
            dest, oggetto, testo = mail
            dest = dest if isinstance(dest, list) else [dest]
            return avvisi.spedisci((dest, oggetto, testo, "<p>" + testo.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>") + "</p>", []), dominio.mail_persona)
        except Exception as e:                          # noqa: BLE001
            return f"errore: {type(e).__name__}: {str(e)[:150]}"

    def _rc_scrivi(self, io, p):
        chi = io["nome"] or io["login"]
        amm = io["ruolo"] == "amm"
        try:
            m = re.fullmatch(r"/api/rc/(apertura|fatturare)", p)
            if m:
                dati = self._corpo()
                if m[1] == "fatturare":
                    mie = {c["codice"]: c for c in self._mie_commesse(io)}
                    c = mie.get(str(dati.get("commessa") or ""))
                    if not c:
                        return self._invia(400, {"error": "Scegli una delle tue commesse aperte."})
                    capo = c["capo"] or io["nome"]
                else:
                    capo = io["nome"]
                rid, err = richieste.crea(m[1], dati, chi, capo)
                if err:
                    return self._invia(400, {"error": err})
                r = richieste.leggi(rid)
                self._registra_mail(None, f"mail richiesta {m[1]} #{rid}", self._rc_mail(richieste.mail_nuova(r)))
                return self._invia(200, r)
            m = re.fullmatch(r"/api/rc/importa/(S\d{4})", p)
            if m and self.command == "POST":
                if not amm:
                    return self._invia(403, {"error": "Solo l'Amministrazione."})
                n = richieste.importa_in_scheda(m[1], chi)
                return self._invia(200, dict(archivio.leggi(m[1]), importati=n))
            m = re.fullmatch(r"/api/rc/(\d{1,9})/allegati", p)
            if m and self.command == "POST":
                r = richieste.leggi(int(m[1]))
                if not r:
                    return self._invia(404, {"error": "Richiesta non trovata."})
                if not amm and not (stessa_persona(io["nome"], r["capo"]) or stessa_persona(io["nome"], r["creata_da"])):
                    return self._invia(403, {"error": "Non è una tua richiesta."})
                if not amm and r["stato"] != "inviata":
                    return self._invia(400, {"error": "La richiesta è già stata presa in carico: non si possono aggiungere documenti."})
                n = int(self.headers.get("Content-Length") or 0)
                if n > archivio.MAX_ALLEGATO:
                    raise ValueError("file troppo grande (massimo 50 MB)")
                nome = unquote((parse_qs(urlsplit(self.path).query).get("nome") or [""])[0])
                return self._invia(200, richieste.allega(int(m[1]), nome, self.rfile.read(n), chi))
            m = re.fullmatch(r"/api/rc/allegato/(\d+)", p)
            if m and self.command == "DELETE":
                x = richieste.allegato(int(m[1]))
                if not x:
                    return self._invia(404, {"error": "Documento non trovato."})
                r = x[2]
                if not amm and not (stessa_persona(io["nome"], r["capo"]) or stessa_persona(io["nome"], r["creata_da"])):
                    return self._invia(403, {"error": "Non è una tua richiesta."})
                if not amm and r["stato"] != "inviata":
                    return self._invia(400, {"error": "La richiesta è già stata presa in carico."})
                richieste.togli_allegato(int(m[1]), chi)
                return self._invia(200, {"ok": True})
            m = re.fullmatch(r"/api/rc/(\d{1,9})", p)
            if m and self.command in ("PUT", "DELETE"):
                r = richieste.leggi(int(m[1]))
                if not r:
                    return self._invia(404, {"error": "Richiesta non trovata."})
                if not amm and not (stessa_persona(io["nome"], r["capo"]) or stessa_persona(io["nome"], r["creata_da"])):
                    return self._invia(403, {"error": "Non è una tua richiesta."})
                if self.command == "DELETE":
                    r, err = richieste.elimina(int(m[1]), chi)
                    azione = "ritirato"
                else:
                    dati = self._corpo()
                    if r["tipo"] == "fatturare" and not amm:
                        c = {x["codice"]: x for x in self._mie_commesse(io)}.get(str(dati.get("commessa") or ""))
                        if not c:
                            return self._invia(400, {"error": "Scegli una delle tue commesse aperte."})
                    r, err = richieste.modifica(int(m[1]), dati, r["capo"], chi=chi)
                    azione = "modificato"
                if err:
                    return self._invia(400, {"error": err})
                if not amm:                         # l'Amministrazione sa subito che la richiesta è cambiata
                    self._registra_mail(None, f"mail richiesta #{r['id']} {azione}", self._rc_mail(richieste.mail_cambio(r, azione, chi)))
                return self._invia(200, {"ok": True, "richiesta": r})
            m = re.fullmatch(r"/api/rc/(\d{1,9})/stato", p)
            if m:
                if not amm:
                    return self._invia(403, {"error": "Le richieste le gestisce l'Amministrazione."})
                d = self._corpo()
                prima = richieste.leggi(int(m[1]))
                r, err = richieste.cambia_stato(int(m[1]), d.get("stato"), d.get("esito"), d.get("nota"), chi)
                if err:
                    return self._invia(400, {"error": err})
                if not prima or (prima["stato"], prima["esito"]) != (r["stato"], r["esito"]):   # niente mail doppie se si preme due volte
                    self._registra_mail(None, f"mail esito richiesta #{r['id']}", self._rc_mail(richieste.mail_esito(r)))
                return self._invia(200, r)
        except ValueError as e:
            return self._invia(400, {"error": str(e)})
        return self._invia(404, {"error": "Richiesta sconosciuta."})

    def _allegati(self, io, p):
        """Carica e toglie documenti: solo l'Amministrazione. Il corpo della richiesta è il file stesso."""
        if io["ruolo"] != "amm":
            return self._invia(403, {"error": "I documenti li allega l'Amministrazione."})
        chi = io["nome"] or io["login"]
        try:
            m = re.fullmatch(r"/api/allegati/(S\d{4}[A-Z]{0,4}\d{0,3})", p)
            if m and self.command == "POST":
                q = parse_qs(urlsplit(self.path).query)
                n = int(self.headers.get("Content-Length") or 0)
                if n > archivio.MAX_ALLEGATO:
                    raise ValueError("file troppo grande (massimo 50 MB)")
                riga = (q.get("riga") or [""])[0]
                a = archivio.aggiungi_allegato(m[1], unquote((q.get("nome") or [""])[0]), int(riga) if riga.isdigit() else None, self.rfile.read(n), chi)
                return self._invia(200, a)
            m = re.fullmatch(r"/api/allegati/(S\d{4}[A-Z]{0,4}\d{0,3})/riga/(\d+)", p)
            if m and self.command == "DELETE":
                archivio.togli_riga_documenti(m[1], int(m[2]), chi)
                return self._invia(200, archivio.allegati_di(m[1]))
            m = re.fullmatch(r"/api/allegato/(\d+)", p)
            if m and self.command == "DELETE":
                cod = archivio.elimina_allegato(int(m[1]), chi)
                return self._invia(200, archivio.allegati_di(cod))
        except ValueError as e:
            return self._invia(400, {"error": str(e)})
        return self._invia(404, {"error": "Richiesta sconosciuta."})

    def _pdf_verbale(self, p):
        m = re.fullmatch(r"/api/verbale/(S\d{4}[A-Z]{0,4}\d{0,3})\.pdf", p)
        if not m or not archivio.leggi(m[1]):
            return self._invia(404, {"error": "Scheda sconosciuta."})
        try:
            dati = verbale_pdf(m[1])
        except Exception as e:                      # noqa: BLE001
            print("ERRORE verbale", type(e).__name__, e)
            dati = None
        if not dati:
            return self._invia(503, {"error": "Il verbale in PDF non è disponibile (manca Chromium)."})
        return self._invia(200, dati, "application/pdf")

    def _registra_mail(self, cod, azione, riepilogo):
        with archivio._db(None) as c:
            archivio._evento(c, "sistema", cod, azione, riepilogo[:500])

    def _avvisa_team(self, cod, nuovi_membri, testo):
        """«Accesso a…» a chi è stato aggiunto al team (solo se la commessa esiste già sul file server)."""
        try:
            dati = archivio.leggi(cod)["dati"]
            r = [f"{m['p']}: " + avvisi.spedisci(avvisi.mail_accesso(cod, dati, m, testo), dominio.mail_persona) for m in nuovi_membri]
        except Exception as e:                          # noqa: BLE001
            r = [f"errore: {type(e).__name__}: {str(e)[:150]}"]
        self._registra_mail(cod, "mail accesso al team", "; ".join(r))

    def _avvisa_cloud(self, cod, link):
        """Mail a chi è stato abilitato alla copia su SharePoint, una volta sola per persona (finché resta nell'elenco)."""
        try:
            sc = archivio.leggi(cod)
            dati = sc["dati"]
            if not link.startswith("https://") or not dati.get("cloud"):
                return
            elenco = dati.get("cloud_persone", [])
            gia = set(dati.get("cloud_avvisati", []))
            r = []
            for x in elenco:
                if x["email"] in gia:
                    continue
                r.append(f"{x['email']}: " + avvisi.spedisci(avvisi.mail_cloud(cod, dati, x, dati["cloud"], link), dominio.mail_persona))
                gia.add(x["email"])
            dati["cloud_avvisati"] = sorted(gia & {x["email"] for x in elenco})
            with archivio._db(None) as c:
                c.execute("UPDATE schede SET dati=? WHERE codice=?", (json.dumps(dati, ensure_ascii=False), cod))
            if r:
                self._registra_mail(cod, "mail accesso da fuori", "; ".join(r))
        except Exception as e:                          # noqa: BLE001
            self._registra_mail(cod, "mail accesso da fuori", f"errore: {type(e).__name__}: {str(e)[:150]}")

    def _avvisa_errore(self, cod, testo):
        """Errore dello script: una mail all'IT al massimo ogni ora per commessa."""
        try:
            with archivio._db(None) as c:
                recente = c.execute("SELECT 1 FROM eventi WHERE codice=? AND azione='mail errore' AND quando > ?",
                                    (cod, (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S"))).fetchone()
            if recente:
                return
            r = avvisi.spedisci(avvisi.mail_errore(cod, testo), dominio.mail_persona)
        except Exception as e:                          # noqa: BLE001
            r = f"errore: {type(e).__name__}: {str(e)[:150]}"
        self._registra_mail(cod, "mail errore", r)

    def _avvisa_revisione(self, cod, rev):
        try:
            try:
                pdf = verbale_pdf(cod)
            except Exception:                           # noqa: BLE001
                pdf = None
            r = avvisi.spedisci(avvisi.mail_revisione(cod, archivio.leggi(cod)["dati"], rev, pdf), dominio.mail_persona)
        except Exception as e:                          # noqa: BLE001
            r = f"errore: {type(e).__name__}: {str(e)[:150]}"
        self._registra_mail(cod, "mail nuova revisione verbale", r)

    def _avvisa(self, cod, testo):
        """Mail di apertura (capo + commesse@), una sola volta, alla prima creazione. Mai bloccante."""
        try:
            sc = archivio.leggi(cod)
            m = avvisi.VARIANTE.fullmatch(cod)
            madre = (archivio.leggi(m[1]) or {}).get("dati") if m else None
            try:
                pdf = verbale_pdf(cod)
            except Exception:                           # noqa: BLE001
                pdf = None
            riepilogo = avvisi.invia_tutte(cod, sc["dati"], testo, dominio.mail_persona, madre=madre, verbale=pdf)
        except Exception as e:                          # noqa: BLE001
            riepilogo = f"errore: {type(e).__name__}: {str(e)[:150]}"
        with archivio._db(None) as c:
            archivio._evento(c, "sistema", cod, "mail di apertura", riepilogo[:500])

    def _script(self, metodo, p):
        """Lo script del server: con la chiave, legge le richieste e risponde con l'esito. Chiuso se la chiave non è impostata."""
        k = chiave_script()
        if not k:
            return self._invia(503, {"error": "Chiave dello script non impostata."})
        if not hmac.compare_digest(self.headers.get("X-Chiave", ""), k):
            return self._invia(403, {"error": "Chiave non valida."})
        try:
            if metodo == "GET" and p.startswith("/api/verbale/"):
                return self._pdf_verbale(p)
            m = re.fullmatch(r"/api/allegato/(\d+)", p)
            if metodo == "GET" and m:
                r = archivio.allegato(int(m[1]))
                if not r or not r[1].is_file():
                    return self._invia(404, {"error": "Documento non trovato."})
                return self._download(*r)
            m = re.fullmatch(r"/api/allegato-ok/(\d+)", p)
            if metodo == "POST" and m:
                archivio.allegato_copiato(int(m[1]), str(self._corpo().get("percorso", "")))
                return self._invia(200, {"ok": True})
            if metodo == "GET":
                rich = archivio.richieste()
                try:                                # nome della persona -> utenza del dominio (sAMAccountName)
                    sam = dominio.sam_persone()
                except Exception:                   # noqa: BLE001
                    sam = {}
                for r in rich:
                    nomi = {r["dati"].get("capo", "")} | {x["p"] for x in r["dati"].get("team", [])}
                    r["persone"] = {n: sam.get(dominio.chiave(n)) for n in nomi if n}
                return self._invia(200, rich)
            cod = p.rsplit("/", 1)[1]
            d = self._corpo()
            if p.startswith("/api/esito-adozione/"):
                archivio.esito_adozione(cod, str(d.get("nome", "")), int(d.get("rev_base", -1)))
                return self._invia(200, {"ok": True})
            if p.startswith("/api/esito-team/"):
                archivio.esito_team(cod, d.get("rev", 0), d.get("presi") or [], d.get("mancanti") or [])
                return self._invia(200, {"ok": True})
            if p.startswith("/api/esito-cloud/"):
                archivio.esito_cloud(cod, str(d.get("testo", "")))
                if d.get("link"):
                    self._avvisa_cloud(cod, str(d["link"]))
                return self._invia(200, {"ok": True})
            prima = (archivio.leggi(cod) or {}).get("stato")
            archivio.esito(cod, d.get("stato", ""), str(d.get("testo", "")))
            if d.get("stato") == "creata" and prima != "creata":
                self._avvisa(cod, str(d.get("testo", "")))
                try:
                    richieste.chiudi_per_codice(cod)
                except Exception as e:                  # noqa: BLE001
                    print("ERRORE chiusura richieste", type(e).__name__, e)
                team = (archivio.leggi(cod) or {}).get("dati", {}).get("team") or []
                if team:
                    self._avvisa_team(cod, team, str(d.get("testo", "")))
            elif d.get("stato") == "errore":
                self._avvisa_errore(cod, str(d.get("testo", "")))
            return self._invia(200, {"ok": True})
        except ValueError as e:
            return self._invia(400, {"error": str(e)})


if __name__ == "__main__":
    print("Apertura commesse su http://127.0.0.1:8087/")
    threading.Thread(target=ciclo_richieste, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORTA_APERTURA", "8087"))), Gestore).serve_forever()
