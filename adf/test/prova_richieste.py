"""Prova di tutto il giro senza Cloudflare: il vero api/worker.js gira in Chromium con un D1 finto (SQLite vero, stesso SQL),
il Mac mini usa il vero adf_sync.py e la pagina dei tecnici (adf/index.html) parla col worker. Uso: python adf/test/prova_worker.py"""
import base64
import io
import json
import os
import sys
import tempfile
import urllib.error
from pathlib import Path

from playwright.sync_api import sync_playwright

QUI = Path(__file__).resolve().parent
RADICE = QUI.parent
sys.path.insert(0, str(RADICE.parent / "interventi-fiora"))
import adf_sync as S  # noqa: E402
import archivio as A  # noqa: E402
import sqlite3  # noqa: E402

API = "https://adf.test"
PW_FIRMA, CHIAVE = "f" * 40, "k" * 40
d = tempfile.mkdtemp()
A.DATI = Path(d)
DBM = os.path.join(d, "mac.db")
nube = sqlite3.connect(":memory:", check_same_thread=False)
nube.row_factory = sqlite3.Row

PONTE = """
(() => {
  const D = (sql) => ({
    _p: [],
    bind(...p){ this._p = p; return this; },
    async run(){ const r = await window.sql(sql, this._p); return { success: true, meta: { changes: r.changes } }; },
    async first(){ const r = await window.sql(sql, this._p); return r.rows[0] || null; },
    async all(){ const r = await window.sql(sql, this._p); return { results: r.rows }; },
  });
  window.DBF = { prepare: D, async batch(l){ const o = []; for(const x of l) o.push(await x.run()); return o; } };
})();
"""


def firma_e_orari(page, attivita, ini, fin):
    page.fill("[name=attivita]", attivita); page.fill("[name=ora_inizio]", ini); page.fill("[name=ora_fine]", fin)
    page.fill("[name=firmatario]", "Mario Rossi")
    b = page.locator("#firma").bounding_box()
    page.mouse.move(b["x"] + 30, b["y"] + 30); page.mouse.down(); page.mouse.move(b["x"] + 120, b["y"] + 70, steps=5); page.mouse.move(b["x"] + 200, b["y"] + 40, steps=5); page.mouse.up()


def sql(q, p):
    cur = nube.execute(q, [bytes(x) if isinstance(x, list) else x for x in p])
    nube.commit()
    return {"rows": [dict(r) for r in cur.fetchall()] if cur.description else [], "changes": cur.rowcount}


with sync_playwright() as pw:
    b = pw.chromium.launch()
    wp = b.new_page()
    wp.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body="<html></html>"))
    wp.goto("https://worker.test/")
    wp.expose_function("sql", sql)
    wp.evaluate(PONTE)
    wp.evaluate("""async (src) => { const m = await import(URL.createObjectURL(new Blob([src], {type: 'text/javascript'})));
        window.W = m.default; window.ENV = { DB: window.DBF, FIRMA: '%s', CHIAVE_MAC: '%s' }; }""" % (PW_FIRMA, CHIAVE), (RADICE / "api/worker.js").read_text())

    def chiama_worker(metodo, percorso, headers, corpo_b64):
        return wp.evaluate("""async ([m, p, h, c]) => {
            const init = { method: m, headers: h }; if(c) init.body = Uint8Array.from(atob(c), x => x.charCodeAt(0));
            const r = await window.W.fetch(new Request('%s' + p, init), window.ENV);
            const buf = new Uint8Array(await r.arrayBuffer()); let s = ''; for(const x of buf) s += String.fromCharCode(x);
            return { status: r.status, body: btoa(s), headers: Object.fromEntries(r.headers) };
        }""" % API, [metodo, percorso, headers, corpo_b64])

    class Risp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def apri(req, timeout=0):
        r = chiama_worker(req.get_method(), req.full_url[len(API):], dict(req.header_items()), base64.b64encode(req.data).decode() if req.data else "")
        corpo = base64.b64decode(r["body"])
        if r["status"] >= 400:
            raise urllib.error.HTTPError(req.full_url, r["status"], "", {}, io.BytesIO(corpo))
        return Risp(corpo)

    sv = S.Servizio(API, CHIAVE, apri=apri)

    # === richieste dei clienti (pagina pubblica Teatek) ===
    S.sincronizza(sv, DBM)                                    # il Mac mini prepara il servizio
    mail = []
    S.AVVISO_RICHIESTE = lambda nuove: mail.extend(nuove)

    def pubblico(corpo, ip="1.2.3.4"):
        r = chiama_worker("POST", "/richiesta", {"Content-Type": "application/json", "CF-Connecting-IP": ip}, base64.b64encode(json.dumps(corpo).encode()).decode())
        return r["status"], json.loads(base64.b64decode(r["body"]) or b"{}")

    ok = dict(uid="richiesta-0001", commessa="S2057", odl="912345678", oda="4500012345", data="2026-12-11", fem="FEM2", comune="Grosseto",
              impianto="Depuratore di Prova", coordinate="42.76044, 11.11139", descrizione="Allarme telecontrollo, pompa ferma", sito="")
    s, r = pubblico(ok); assert s == 200 and r["ok"], (s, r)
    s, r = pubblico(ok); assert s == 200                                                      # ripetuta: nessun doppione
    assert nube.execute("SELECT count(*) FROM richieste_clienti").fetchone()[0] == 1
    print("1 richiesta valida ricevuta; la stessa inviata due volte conta una volta")
    for campo, val in (("odl", ""), ("oda", ""), ("data", "11/12/2026"), ("fem", "FEM9"), ("comune", "Roma"), ("impianto", ""), ("coordinate", ""), ("descrizione", ""), ("commessa", "S1941")):
        s, r = pubblico(dict(ok, uid="x-" + campo + "-00001", **{campo: val})); assert s == 400, (campo, s, r)
    s, _ = pubblico(dict(ok, uid="trappola-0001", sito="http://spam.example")); assert s == 200      # i programmi automatici credono di avercela fatta...
    assert nube.execute("SELECT count(*) FROM richieste_clienti WHERE uid='trappola-0001'").fetchone()[0] == 0   # ...ma non entra niente
    print("2 campi mancanti o fuori elenco (FEM, Comune, commessa) rifiutati; il campo-trappola scarta lo spam")
    nube.execute("DELETE FROM tentativi")
    for i in range(8):
        s, _ = pubblico(dict(ok, uid="limite-%04d" % i, odl="9000%d" % i), ip="9.9.9.9"); assert s == 200, (i, s)
    s, r = pubblico(dict(ok, uid="limite-9999"), ip="9.9.9.9"); assert s == 429, (s, r)
    s, _ = pubblico(dict(ok, uid="altro-ip-0001", odl="777"), ip="8.8.8.8"); assert s == 200
    print("3 dopo 8 richieste in un'ora dallo stesso indirizzo scatta il blocco (429); un altro indirizzo passa")
    nube.execute("DELETE FROM richieste_clienti WHERE uid LIKE 'limite-%' OR uid='altro-ip-0001'")
    pubblico(dict(ok, uid="richiesta-0002", odl="912345678", coordinate="42°45'37\" N 11°06'41\" E"), ip="7.7.7.7")        # stesso ODL e ODA: duplicato; coordinate in gradi
    pubblico(dict(ok, uid="richiesta-0003", odl="912345679", oda="4500012346", fem="FEM1", coordinate="42.5, 11.2"), ip="7.7.7.7")

    # --- il Mac mini le ritira
    st = S.sincronizza(sv, DBM)
    assert st["ok"], st
    assert nube.execute("SELECT count(*) FROM richieste_clienti").fetchone()[0] == 0
    elenco = [x for x in A.elenco(DBM, "S2057")]
    assert sorted(x["odl"] for x in elenco) == ["912345678", "912345679"], [x["odl"] for x in elenco]
    o1 = next(x for x in elenco if x["odl"] == "912345678")
    assert o1["stato"] == "Da confermare apertura" and o1["priorita"] == "FEM2" and o1["comune"] == "Grosseto" and o1["coordinate"] == "42.76044,11.11139" and o1["ricevuto_il"]
    assert o1["data_richiesta"] == "2026-12-11" and o1["intervento"] == "Allarme telecontrollo, pompa ferma" and o1["impianto"] == "Depuratore di Prova"
    print("4 il Mac mini ha creato 2 ODL in S2057 «Da confermare apertura» con tutti i campi; il cloud è vuoto")
    assert sorted(n["esito"] for n in mail) == ["creato", "creato", "duplicato"], [n["esito"] for n in mail]
    print("5 avviso mail richiesto per 3 richieste (2 nuove, 1 duplicata, che non crea un secondo ODL)")
    assert A.elenco_campo("S2057", DBM) == []                                                   # i tecnici non vedono le richieste da confermare
    n2 = A.leggi(next(x for x in elenco if x["odl"] == "912345679")["id"], DBM)
    assert n2["priorita"] == "FEM1"
    assert S.sincronizza(sv, DBM)["ok"] and len(A.elenco(DBM, "S2057")) == 2                      # riletture: niente doppioni
    A.conferma_apertura(o1["id"], "Baglioni", DBM)
    assert [x["odl"] for x in A.elenco_campo("S2057", DBM)] == ["912345678"]
    try:
        A.conferma_apertura(o1["id"], "Baglioni", DBM); raise SystemExit("doppia conferma accettata")
    except ValueError:
        pass
    print("6 i tecnici non vedono le richieste finché l'ufficio non conferma; dopo la conferma sì (una volta sola)")

    # --- la pagina pubblica, vera
    page = b.new_page(viewport={"width": 390, "height": 900})
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.add_init_script("window.ADF_API = '%s'" % API)

    def instrada(route):
        req = route.request
        if req.url.startswith(API):
            r = chiama_worker(req.method, req.url[len(API):], {k: v for k, v in req.headers.items() if k.lower() in ("authorization", "content-type", "x-chiave")} | {"CF-Connecting-IP": "5.5.5.5"},
                              base64.b64encode(req.post_data_buffer or b"").decode())
            if req.method == "OPTIONS":
                return route.fulfill(status=204, headers={"access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*"})
            return route.fulfill(status=r["status"], body=base64.b64decode(r["body"]), headers={"content-type": "application/json", "access-control-allow-origin": "*"})
        f = RADICE / req.url.split("/adf/", 1)[1] if "/adf/" in req.url else None
        if f and f.is_dir():
            f = f / "index.html"
        if f and f.is_file():
            return route.fulfill(status=200, body=f.read_bytes(), content_type={".html": "text/html", ".png": "image/png"}.get(f.suffix, "application/octet-stream"))
        route.fulfill(status=404, body="")
    page.route("**/*", instrada)
    page.goto("https://hub.test/adf/teatek/")
    assert page.locator("#fem label").count() == 5 and page.locator("select[name=comune] option").count() == 14
    page.click("#invia")
    assert "ODL" in page.inner_text("#err")
    page.fill("[name=odl]", "912999001"); page.fill("[name=oda]", "4500099001")
    page.click("#fem label:nth-child(3)")
    page.select_option("select[name=comune]", "Orbetello"); page.fill("[name=impianto]", "Pozzo Albinia")
    page.fill("[name=coordinate]", "42°26' N"); page.fill("[name=descrizione]", "Quadro elettrico in avaria")
    page.click("#invia"); assert "coordinate" in page.inner_text("#err").lower()
    page.fill("[name=coordinate]", "42.43967, 11.21765")
    page.click("#invia"); page.wait_for_selector("#ok:not([hidden])", timeout=8000)
    assert "912999001" in page.inner_text("#riep") and "FEM3" in page.inner_text("#riep") and "Orbetello" in page.inner_text("#riep")
    page.screenshot(path=str(QUI / "richiesta-ok.png"))
    S.sincronizza(sv, DBM)
    x = next(i for i in A.elenco(DBM, "S2057") if i["odl"] == "912999001")
    assert x["priorita"] == "FEM3" and x["comune"] == "Orbetello" and x["coordinate"] == "42.43967,11.21765" and x["stato"] == "Da confermare apertura"
    assert not errs, errs
    print("7 la pagina vera: errori chiari, invio riuscito, la richiesta arriva nel Mac mini; nessun errore JavaScript")
    page.click("#nuova"); assert page.locator("#f:not([hidden])").count() == 1 and page.input_value("[name=odl]") == ""
    print("TUTTO OK")
    b.close()
