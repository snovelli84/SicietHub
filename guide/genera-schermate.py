"""Schermate per le guide dei capi con DATI DI FANTASIA: parte dai dati veri (sul Mac mini) e sostituisce
nomi, clienti, descrizioni, codici e importi prima di fotografare la pagina. Non salva mai i dati veri.
Uso: python3 genera-schermate.py"""
import json
import re
import sys
from pathlib import Path

QUI = Path(__file__).resolve().parent
HUB = QUI.parent / "hub-interno"
sys.path.insert(0, str(HUB))
import capi  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

NOME_VERO = "Roberto Benni"          # un capo con molte commesse: solo per prendere la forma dei dati
FINTO = "ROSSI MARIO"
FATTORE = 0.41                       # importi scalati
PCT = ("pct", "quota")


class Mappa:
    def __init__(self, fmt):
        self.fmt, self.m = fmt, {}

    def __call__(self, v):
        return self.m.setdefault(v, self.fmt(len(self.m) + 1))


def scala(x, k=""):
    if isinstance(x, dict):
        return {a: scala(b, a) for a, b in x.items()}
    if isinstance(x, list):
        return [scala(b, k) for b in x]
    if isinstance(x, float) and not any(p in k for p in PCT) and k != "giorni_ritardo":
        return round(x * FATTORE, 2)
    return x


def commesse_html():
    t = capi.DASHBOARD.read_text(encoding="utf-8")
    i = t.index(capi.SEGNO) + len(capi.SEGNO)
    blocco, fine = json.JSONDecoder().raw_decode(t, i)
    d = capi.filtra(blocco["dati"], NOME_VERO)
    d["override"], d["escluse"] = {}, {}
    d["riconciliazione"]["verifiche"] = []
    cod, cli, des = Mappa(lambda n: f"S{2000 + n * 7}"), Mappa(lambda n: f"CLIENTE ESEMPIO {chr(64 + n)} S.p.A."), Mappa(lambda n: f"IMPIANTO DI ESEMPIO {n}")
    for c in d["commesse"]:
        base = c["codice"]
        c["_nuovo"] = cod(base)
    def cambia_codice(m):
        return cod.m.get(m.group(0)[:5], m.group(0)[:5]) + m.group(0)[5:]
    for c in d["commesse"]:
        c["cliente"] = cli(c.get("cliente") or "")
        c["descrizione"] = des(c.get("descrizione") or "")
        c["capo"], c["capi"] = FINTO, [FINTO]
        for v in c.get("varianti", []):
            v["descrizione"] = "Variante di esempio"
        for f in c.get("fatture_incassi", []):
            f["nr"], f["pdf"] = "000001", False
        c["anomalie"] = []
    s = json.dumps(scala(d), ensure_ascii=False)
    s = re.sub(r"S\d{4}(?![0-9])[A-Z0-9]*", lambda m: cambia_codice(m), s)
    d2 = json.loads(s)
    for c in d2["commesse"]:
        c.pop("_nuovo", None)
    nuovo = {"dati": d2, "sorgenti": None, "generato": blocco.get("generato")}
    tmp = QUI / "_tmp_dashboard.html"
    tmp.write_text(t[:i] + json.dumps(nuovo, ensure_ascii=False).replace("</", "<\\/") + t[fine:], encoding="utf-8")
    try:
        return capi.pagina(FINTO.split()[1] + " " + FINTO.split()[0], percorso=tmp).decode("utf-8")
    finally:
        tmp.unlink(missing_ok=True)


def pagamenti_dati(j):
    forn, piva, cod, des = Mappa(lambda n: f"FORNITORE ESEMPIO {n} S.r.l."), Mappa(lambda n: f"{12345670000 + n * 111}"), Mappa(lambda n: f"S{2000 + n * 7}"), Mappa(lambda n: f"IMPIANTO DI ESEMPIO {n}")
    for n, f in enumerate(j["fatture"], 1):
        f["fornitore"] = forn(f["fornitore"])
        f["fornitore_piva"], f["fornitore_codice"] = piva(f["fornitore_piva"]), f"{n:05d}"
        f["numero_fornitore"], f["numero"] = f"{n * 13}/2026", f"{n:06d}"
        for k in ("imponibile", "totale", "da_pagare"):
            f[k] = round(f[k] * FATTORE, 2)
        for c in f["commesse"]:
            c["varianti"] = [cod(v[:5]) + v[5:] for v in c["varianti"]]
            c["commessa"] = cod(c["commessa"])
            c["descrizione"] = des(c["descrizione"])
            c["imponibile"] = round(c["imponibile"] * FATTORE, 2)
            c["responsabile"] = FINTO
        f["responsabili"] = [FINTO]
        f["ordini"] = [dict(o, numero=f"26/{n:05d}") for o in f["ordini"]]
    j["capi_elenco"] = [FINTO]
    return j


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        # --- SICIET Commesse
        pg = b.new_page(viewport={"width": 1400, "height": 850})
        pg.set_content(commesse_html(), wait_until="load")
        pg.wait_for_timeout(1000)
        pg.get_by_text("Le mie commesse", exact=True).first.click()
        pg.wait_for_timeout(800)
        pg.screenshot(path=str(QUI / "g-commesse-2.png"))
        # --- SICIET Pagamenti (dati veri filtrati al volo, mai salvati)
        ctx = b.new_context(viewport={"width": 1400, "height": 850}, extra_http_headers={
            "X-Hub-Utente": NOME_VERO, "X-Hub-Solo-Mie": "1", "X-Hub-Gruppi": "R_CapiCommessa", "X-Hub-Login": "capo"})
        pg = ctx.new_page()
        def risposta(route):
            r = route.fetch()
            route.fulfill(response=r, body=json.dumps(pagamenti_dati(r.json()), ensure_ascii=False))
        pg.route("**/api/fatture", risposta)
        pg.goto("http://127.0.0.1:8082/", wait_until="networkidle")
        pg.wait_for_timeout(1500)
        pg.screenshot(path=str(QUI / "g-pag-1.png"))
        b.close()


main()
