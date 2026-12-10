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

    # --- il Mac mini prepara utenti e ODL
    o = A.crea(dict(odl="911000001", oda="4200000001", comune="Scansano", impianto="Nodo Aione", intervento="Ripristino", commessa="S1856"), "t", DBM)
    altro = A.crea(dict(odl="911000002", oda="4200000002", comune="Grosseto", impianto="X", intervento="Y", commessa="S1941"), "t", DBM)
    u, pw = A.crea_utente_adf("mario.rossi", "Mario Rossi", ["S1856"], "t", DBM)
    st = S.sincronizza(sv, DBM)
    assert st["ok"] is not False and "errore" not in st["esito"], st
    print("1 sincronizzazione Mac→cloud:", st["esito"])

    def tecnico(metodo, percorso, corpo=None, gettone=None, raw=None, ctype="application/json"):
        h = {"Content-Type": ctype}
        if gettone:
            h["Authorization"] = "Bearer " + gettone
        r = chiama_worker(metodo, percorso, h, base64.b64encode(raw if raw is not None else json.dumps(corpo).encode() if corpo is not None else b"").decode())
        return r["status"], json.loads(base64.b64decode(r["body"]) or b"{}")

    # --- accesso: password giusta (compatibilità PBKDF2 Python/WebCrypto), sbagliata, blocco
    s, r = tecnico("POST", "/login", dict(login="mario.rossi", password=pw))
    assert s == 200 and r["commesse"] == ["S1856"], (s, r)
    gettone = r["gettone"]
    print("2 login corretto: gettone ricevuto, commesse", r["commesse"])
    for _ in range(8):
        s, _r = tecnico("POST", "/login", dict(login="mario.rossi", password="sbagliata"))
    assert s == 401
    s, _r = tecnico("POST", "/login", dict(login="mario.rossi", password=pw))
    assert s == 429, s
    print("3 dopo 8 errori il login è bloccato (429)")
    nube.execute("DELETE FROM tentativi")
    s, r = tecnico("GET", "/odl")
    assert s == 401
    s, r = tecnico("GET", "/odl", gettone=gettone)
    assert s == 200 and [x["odl"] for x in r["odl"]] == ["911000001"], r         # solo la sua commessa
    assert not {"importo", "n_consuntivo"} & set(r["odl"][0])
    print("4 elenco ODL: solo la commessa abilitata")

    chiave = r["odl"][0]["chiave"]
    rap = dict(uid="rapporto-0001", odl_chiave=chiave, data="2026-12-09", stato="Completato", ore=6, attivita="Sostituito misuratore", materiali="2 connettori", note="", caposquadra="Tabosa", secondo_tecnico="Grossi")
    s, r = tecnico("POST", "/rapporti", rap, gettone)
    assert s == 200, r
    s, r = tecnico("POST", "/rapporti", rap, gettone)
    assert s == 200                                                                 # ripetuto: nessun doppione
    s, r = tecnico("POST", "/rapporti", dict(rap, uid="rapporto-0002", odl_chiave=S.chiave_odl(dict(altro, commessa="S1941"))), gettone)
    assert s == 400, (s, r)                                                         # ODL di una commessa non sua
    foto = b"\xff\xd8\xff" + bytes(range(256)) * 20
    s, r = tecnico("POST", "/rapporti/rapporto-0001/foto?fid=foto-00000001&nome=a.jpg", gettone=gettone, raw=foto, ctype="image/jpeg")
    assert s == 200, r
    s, r = tecnico("POST", "/rapporti/rapporto-0001/foto?fid=foto-00000002&nome=virus.exe", gettone=gettone, raw=foto)
    assert s == 400
    s, r = tecnico("POST", "/rapporti/rapporto-0001/foto?fid=foto-00000003&nome=grossa.jpg", gettone=gettone, raw=b"x" * 1_300_000)
    assert s == 413
    print("5 rapporto e foto ricevuti; doppione, commessa altrui, file .exe e foto enorme rifiutati")
    assert nube.execute("SELECT count(*) FROM rapporti").fetchone()[0] == 1

    # --- il Mac mini ritira
    st = S.sincronizza(sv, DBM)
    assert st["ok"], st
    r = A.rapporti_di(o["id"], DBM)
    assert len(r) == 1 and r[0]["creato_da"] == "Mario Rossi" and r[0]["attivita"] == "Sostituito misuratore" and len(r[0]["foto"]) == 1
    _, f = A.allegato(r[0]["foto"][0]["id"], DBM)
    assert f.read_bytes() == foto
    assert nube.execute("SELECT count(*) FROM rapporti").fetchone()[0] == 0 and nube.execute("SELECT count(*) FROM foto").fetchone()[0] == 0
    d2 = A.leggi(o["id"], DBM)
    assert d2["stato"] == "Completato" and d2["caposquadra"] == "Tabosa"
    print("6 il Mac mini ha importato rapporto e foto (byte per byte uguali) e il cloud è tornato vuoto")

    # --- revoca
    A.modifica_utente_adf("mario.rossi", "t", attivo=False, db=DBM)
    S.sincronizza(sv, DBM)
    s, r = tecnico("GET", "/odl", gettone=gettone)
    assert s == 401, s
    s, r = tecnico("POST", "/login", dict(login="mario.rossi", password=pw))
    assert s == 401
    print("7 tecnico disattivato: il telefono perde l'accesso subito")
    A.modifica_utente_adf("mario.rossi", "t", attivo=True, db=DBM)
    pw2 = A.modifica_utente_adf("mario.rossi", "t", nuova_password=True, db=DBM)
    S.sincronizza(sv, DBM)
    assert tecnico("GET", "/odl", gettone=gettone)[0] == 401                         # vecchio gettone morto
    assert tecnico("POST", "/login", dict(login="mario.rossi", password=pw))[0] == 401
    assert tecnico("POST", "/login", dict(login="mario.rossi", password=pw2))[0] == 200
    print("8 password cambiata: vecchio gettone e vecchia password non valgono più")
    s, r = tecnico("GET", "/mac/rapporti")
    assert s == 401
    print("9 senza chiave del Mac mini il servizio non risponde")

    # --- la pagina dei tecnici, vera, contro lo stesso worker
    A.modifica_utente_adf("mario.rossi", "t", attivo=True, db=DBM)
    S.sincronizza(sv, DBM)
    page = b.new_page(viewport={"width": 390, "height": 800})
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.add_init_script("window.ADF_API = '%s'" % API)

    def instrada(route):
        req = route.request
        if req.url.startswith(API):
            r = chiama_worker(req.method, req.url[len(API):], {k: v for k, v in req.headers.items() if k.lower() in ("authorization", "content-type", "x-chiave")},
                              base64.b64encode(req.post_data_buffer or b"").decode())
            if req.method == "OPTIONS":
                return route.fulfill(status=204, headers={"access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*"})
            return route.fulfill(status=r["status"], body=base64.b64decode(r["body"]), headers={"content-type": "application/json", "access-control-allow-origin": "*"})
        f = RADICE / (req.url.split("/adf/", 1)[1] or "index.html") if "/adf/" in req.url else None
        if f and f.is_file():
            return route.fulfill(status=200, body=f.read_bytes(), content_type={".html": "text/html", ".js": "text/javascript", ".png": "image/png", ".webmanifest": "application/json"}.get(f.suffix, "text/plain"))
        route.fulfill(status=404, body="")
    page.route("**/*", instrada)
    page.goto("https://hub.test/adf/")
    page.fill("[name=login]", "mario.rossi"); page.fill("[name=password]", pw2 if False else A.modifica_utente_adf("mario.rossi", "t", nuova_password=True, db=DBM))
    S.sincronizza(sv, DBM)
    page.click("#f-login button")
    page.wait_for_selector("[data-k]", timeout=8000)
    assert "Nodo Aione" in page.inner_text("#odl-btn")
    page.click("[data-k]")
    firma_e_orari(page, "Prova dalla pagina vera", "08:00", "12:00")
    jpg = os.path.join(d, "f.jpg")
    page.evaluate("() => 1")
    Path(jpg).write_bytes(base64.b64decode("/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA="))
    page.set_input_files("#file", jpg)
    page.wait_for_timeout(500)
    page.click("#invia")
    page.wait_for_selector("#v-fatto:not([hidden])", timeout=8000)
    page.wait_for_timeout(1500)
    n = nube.execute("SELECT count(*) FROM rapporti").fetchone()[0]
    assert n == 1, n
    st = S.sincronizza(sv, DBM)
    r = A.rapporti_di(o["id"], DBM)
    assert any(x["attivita"] == "Prova dalla pagina vera" and x["ore"] == 4 for x in r), r
    print("10 la pagina dei tecnici ha inviato un rapporto: importato dal Mac mini, errori JS:", errs)
    assert not errs
    # offline: il rapporto resta sul telefono e parte quando torna la rete
    page.context.set_offline(True)
    page.evaluate("() => { document.querySelector('#altro').click() }")
    page.click("[data-k]")
    firma_e_orari(page, "Scritto senza rete", "13:00", "14:30")
    page.click("#invia")
    page.wait_for_selector("#v-fatto:not([hidden])")
    assert "attesa" in page.inner_text("#coda-t"), page.inner_text("#coda-t")
    page.context.set_offline(False)
    page.evaluate("() => window.dispatchEvent(new Event('online'))")
    page.wait_for_timeout(1500)
    assert nube.execute("SELECT count(*) FROM rapporti").fetchone()[0] == 1
    print("11 senza rete il rapporto resta sul telefono e parte da solo al ritorno")
    page.screenshot(path=str(Path(d) / "adf.png"))
    b.close()
print("TUTTO OK")
