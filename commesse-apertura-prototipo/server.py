"""PROTOTIPO: apertura commesse partendo da Mago. Legge soltanto; non crea cartelle, gruppi né email."""
import json
import re
import sys
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

QUI = Path(__file__).resolve().parent
DESIGN = QUI.parent / "design"
sys.path.append(str(QUI.parent / "pagamenti-fornitori"))
from pagamenti import mago                      # noqa: E402  (collegamento in sola lettura)
import dominio                                  # noqa: E402

AMMESSI = {"127.0.0.1", "10.10.60.14", "10.10.60.2"}   # Mac mini e PC di Simone: niente password
SQL = """select j.Job, j.Description, c.CompanyName, j.GroupCode, j.TBCreated
from SICIET_M4.dbo.MA_Jobs j
left join SICIET_M4.dbo.MA_CustSupp c on c.CustSupp = j.Customer and c.CustSuppType = 3211264
where j.Job like 'S[0-9][0-9][0-9][0-9]%' and (j.TBCreated >= dateadd(day, -60, getdate())
  or j.Job in (select left(v.Job, 5) from SICIET_M4.dbo.MA_Jobs v      -- madri delle varianti recenti, anche se vecchie
               where v.Job like 'S[0-9][0-9][0-9][0-9]_%' and v.TBCreated >= dateadd(day, -60, getdate())))
order by j.TBCreated desc"""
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
            for job, descr, cliente, gruppo, creata in k.fetchall():
                job = job.strip()
                m = re.fullmatch(r"S(\d{4})([A-Z]{0,4}\d{0,3})", job)
                if m:
                    righe.append(dict(codice=job, numero=m[1], variante=m[2], descrizione=" ".join((descr or "").split()),
                                      cliente=(cliente or "").strip(), gruppo=(gruppo or "").strip(),
                                      creata=creata.strftime("%Y-%m-%d"), recente=(datetime.now() - creata).days < 60))
            persone, capi = leggi_nomi(k, righe)
        finally:
            c.close()
        _cache[:] = [time.time(), righe, dal_dominio(righe, persone, capi)]
    return _cache[1]


class Gestore(BaseHTTPRequestHandler):
    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8"):
        dati = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dati)

    def do_GET(self):
        if self.client_address[0] not in AMMESSI:
            return self._invia(403, {"error": "Prototipo non accessibile da questa postazione."})
        p = self.path.split("?")[0]
        if p == "/":
            return self._invia(200, (QUI / "index.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/verbale":
            return self._invia(200, (QUI / "verbale.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/verbale.pdf":
            return self._invia(200, (QUI / "esempi/verbale-proposta.pdf").read_bytes(), "application/pdf")
        if p in ("/Verbale-apertura-commessa.docx", "/Verbale-prova-S2056.docx"):
            return self._invia(200, (QUI / "esempi" / p[1:]).read_bytes(),
                               "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        if p == "/api/persone":
            try:
                commesse()
                return self._invia(200, _cache[2])
            except Exception as e:                  # noqa: BLE001
                print("ERRORE Mago", type(e).__name__, e)
                return self._invia(502, {"error": "Mago non risponde."})
        if p == "/api/commesse":
            try:
                return self._invia(200, commesse())
            except Exception as e:                  # noqa: BLE001
                print("ERRORE Mago", type(e).__name__, e)
                return self._invia(502, {"error": "Mago non risponde."})
        m = re.fullmatch(r"/design/((?:logo/)?[\w\-]+\.(css|svg|png))", p)
        if m and (DESIGN / m[1]).is_file():
            tipo = {"css": "text/css; charset=utf-8", "svg": "image/svg+xml", "png": "image/png"}[m[2]]
            return self._invia(200, (DESIGN / m[1]).read_bytes(), tipo)
        return self._invia(404, {"error": "Richiesta sconosciuta."})


if __name__ == "__main__":
    print("Prototipo apertura commesse su http://0.0.0.0:8087/")
    ThreadingHTTPServer(("127.0.0.1", 8087), Gestore).serve_forever()
