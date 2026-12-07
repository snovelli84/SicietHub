"""Pallet, container, Content List e Packing List. Legge Spedizioni da una copia: non scrive mai nell'originale."""
import html
import json
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

QUI = Path(__file__).resolve().parent
ORIGINE = QUI.parent / "spedizioni-locale"
COPIA = QUI / "dati-locali" / "copia-spedizioni"
sys.path.append(str(ORIGINE))
import deposito as D  # noqa: E402

D.DATI = COPIA                      # tutte le funzioni di Spedizioni lavorano sulla copia
INDIRIZZO = "Via Puglia, 6 - Fraz. Albinia - 58015 Orbetello (GR) · www.siciet.it - info@siciet.it"


def voci(commessa):
    if commessa == "DEMO":
        return _voci_demo()
    return _voci_vere(commessa)


def _voci_demo():
    """Esempio: i pezzi della S2040 con arrivi e controlli finti, solo in memoria."""
    out = _voci_vere("S2040")
    canali = [k for k, v in out.items() if v["categoria"] == "Canali"]
    for k in canali[:30] + [k for k in out if k.startswith("IS ")]:
        out[k].update(stato="approvato", approvata=out[k]["qta"])
    for k in canali[30:36]:
        out[k]["stato"] = "arrivato"
    return out


def demo(pezzi, noti, cliente):
    canali = [k for k, v in pezzi.items() if v["categoria"] == "Canali" and v["approvata"]]
    riga = lambda k, q=None: {"codice": k, "qta": f"{q or pezzi[k]['approvata']:g}"}
    ordine = dict(id="o1", po="PE25506-040", linea="110", item_code="DEMO-ITEM", item_desc="HVAC ducts - Substation building",
                  job="PE25506", disegno="DEMO-DWG", fornitore_nome="SICIET", fornitore_codice="", po_cliente="PE25506-040 line 110",
                  destinazione="Livorno Interporto")
    pallet = lambda i, righe, **x: dict(dict(id=f"p{i}", ordine="o1", tipo="PALLET", l="1200", p="800", h="900", tara="20",
                                             lordo=str(180 + 40 * i), container="c1", righe=righe), **x)
    viti = [k for k in ("IS Caps", "IS Screw") if k in pezzi]
    conts = [dict({"numero": "", "sigla": "", "l": "", "p": "", "h": "", "tara": ""}, **(noti[i] if i < len(noti) else {}),
                  id=f"c{i + 1}", sigillo=f"DEMO-{i + 1}", sigillo2="", vettore="", data="2026-12-10", righe=[]) for i in range(2)]
    conts[0]["righe"] = [dict(riga(k), ordine="o1") for k in canali[10:20]]
    conts[1]["righe"] = [dict(riga(k), ordine="o1") for k in canali[20:24]]
    pallets = [pallet(1, [riga(k) for k in canali[:5]]), pallet(2, [riga(k) for k in canali[5:10]]),
               pallet(3, [riga(k, 3000) for k in viti]),
               pallet(4, [riga(k, 2000) for k in viti], container="c2")]
    return salva({}, {"commessa": "DEMO", "cliente": cliente, "prova": True, "ordini": [ordine], "pallet": pallets,
                      "container": conts}, pezzi)


def _voci_vere(commessa):
    """Copia fresca dell'archivio (originale aperto in sola lettura) e pezzi con quantità spedibile."""
    COPIA.mkdir(parents=True, exist_ok=True)
    da = sqlite3.connect(f"file:{ORIGINE / 'data' / 'spedizioni.db'}?mode=ro", uri=True, timeout=20)
    a = sqlite3.connect(COPIA / "spedizioni.db", timeout=20)
    with a:
        da.backup(a)
    da.close()
    a.close()
    sigla = re.sub(r"[^A-Za-z0-9]", "", commessa)
    f = ORIGINE / "data" / f"tabella-{sigla}.json"
    if f.is_file():
        shutil.copy(f, COPIA / f.name)
    out = {}
    for v in D.tutto(commessa)["voci"]:
        ok = (1 if v["pezzo"] else min(v["arrivata"], v["qta"])) if v["stato"] == "approvato" else 0
        out[v["codice"]] = {k: v[k] for k in ("codice", "categoria", "desc_en", "mat_en", "misure", "circuito",
                                              "qta", "um", "peso", "stato")} | {"approvata": ok}
    return out


def cliente_mago(commessa):
    try:
        sys.path.append(str(QUI.parent / "pagamenti-fornitori"))
        from pagamenti import mago
        k = mago.connetti().cursor()
        k.execute("select c.CompanyName from SICIET_M4.dbo.MA_Jobs j join SICIET_M4.dbo.MA_CustSupp c "
                  "on c.CustSupp=j.Customer and c.CustSuppType=3211264 where j.Job=?", (commessa,))
        r = k.fetchone()
        return r[0].strip() if r else ""
    except Exception as e:  # Mago non raggiungibile: il cliente si scrive a mano
        print("Mago:", type(e).__name__, flush=True)
        return ""


def num(v):
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return 0.0


def salva(vecchio, nuovo, pezzi):
    """Controlla le quantità e assegna i numeri di pallet e Packing List (mai riusati)."""
    ordini = {o["id"]: o for o in nuovo["ordini"]}
    contatori = dict(vecchio.get("contatori", {}))
    usati = {}

    def usa(r):
        v = pezzi.get(r["codice"])
        q = num(r["qta"])
        if not v or q <= 0:
            raise ValueError(f"{r['codice']}: pezzo sconosciuto o quantità non valida.")
        usati[r["codice"]] = usati.get(r["codice"], 0) + q
        massimo = v["qta"] if nuovo.get("prova") else v["approvata"]
        if usati[r["codice"]] > massimo + 1e-6:
            raise ValueError(f"{r['codice']}: tra pallet e sfusi {usati[r['codice']]:g}, disponibili {massimo:g}.")

    for p in nuovo["pallet"]:
        o = ordini.get(p.get("ordine"))
        if not o or not str(o.get("po", "")).strip() or not str(o.get("linea", "")).strip():
            raise ValueError("Ogni pallet deve avere una riga d'ordine con numero ordine e linea.")
        for r in p["righe"]:
            usa(r)
        if not p.get("numero"):
            base = f"{o['po']}_{o['linea']}"
            contatori["P" + base] = contatori.get("P" + base, 0) + 1
            p["numero"] = f"{base}_{contatori['P' + base]:02d}"
    for c in nuovo["container"]:
        for r in c.get("righe", []):
            o = ordini.get(r.get("ordine"))
            if not o or not str(o.get("po", "")).strip() or not str(o.get("linea", "")).strip():
                raise ValueError(f"{r['codice']}: al pezzo sfuso serve la riga d'ordine.")
            usa(r)
    for c in nuovo["container"]:
        dentro = [p for p in nuovo["pallet"] if p.get("container") == c["id"]] + c.get("righe", [])
        if dentro and not c.get("pl"):
            o = ordini[dentro[0]["ordine"]]
            base = f"{o['po']}_{o['linea']}"
            contatori["L" + base] = contatori.get("L" + base, 0) + 1
            c["pl"] = f"{base}_{contatori['L' + base]:03d}"
    numeri = [str(c.get("numero", "")).strip() for c in nuovo["container"]]
    numeri = [x for x in numeri if x]          # il nostro numero lo assegna l'utente
    if len(numeri) != len(set(numeri)):
        raise ValueError("Due container hanno lo stesso nostro numero.")
    nuovo["contatori"] = contatori
    return nuovo


def lisl_da(stato, ordine, pezzi):
    """Bozza di LISL dai pallet di una riga d'ordine: dati del collo sulla prima riga di ogni pallet."""
    o = next(x for x in stato["ordini"] if x["id"] == ordine)
    cm = lambda mm: f"{num(mm) / 10:g}" if num(mm) else ""
    righe = []
    for p in (p for p in stato["pallet"] if p["ordine"] == ordine):
        for n, r in enumerate(p["righe"]):
            v = pezzi[r["codice"]]
            riga = dict(disegno=o.get("disegno", ""), marca=r["codice"], descrizione=v["desc_en"], qta=f"{num(r['qta']):g}",
                        peso=f"{v['peso']:g}" if v.get("peso") else "")
            if n == 0:
                netto = num(p.get("lordo")) - num(p.get("tara"))
                riga.update(imballo=p.get("tipo", ""), c_l=cm(p.get("l")), c_p=cm(p.get("p")), c_h=cm(p.get("h")),
                            lordo=f"{num(p.get('lordo')):g}" if num(p.get("lordo")) else "",
                            netto=f"{netto:g}" if netto > 0 else "")
            righe.append(riga)
    for r in (r for c in stato["container"] for r in c.get("righe", []) if r["ordine"] == ordine):
        v = pezzi[r["codice"]]
        righe.append(dict(disegno=o.get("disegno", ""), marca=r["codice"], descrizione=v["desc_en"], qta=f"{num(r['qta']):g}",
                          peso=f"{v['peso']:g}" if v.get("peso") else "", imballo="UNPACKED"))
    testata = {k: o.get(k, "") for k in ("job", "linea", "item_code", "item_desc", "destinazione",
                                         "fornitore_codice", "fornitore_nome")}
    testata.update(commessa=stato["commessa"], ordine=o.get("po", ""), spedizione="1", revisione="0")
    return {"testata": testata, "righe": righe}


# ---------------------------------------------------------------- stampa
def e(v):
    return html.escape(str(v if v not in (None, "") else "—"))


def pesi(p, pezzi):
    netto, mancano = 0.0, 0
    for r in p["righe"]:
        w = pezzi.get(r["codice"], {}).get("peso")
        if w:
            netto += w * num(r["qta"])
        else:
            mancano += 1
    return netto, mancano


def teorico(netto, mancano):
    if not netto:
        return "—"
    return f"{netto:.1f}" + (f" (partial: {mancano} items without weight)" if mancano else "")


def misure(x):
    return " × ".join(str(x.get(k) or "—") for k in ("l", "p", "h"))


def foglio(titolo, numero, campi, corpo, prova):
    cc = "".join(f"<div><span>{e(k)}</span><b>{e(v)}</b></div>" for k, v in campi)
    test = '<div class="test">TEST – items not inspected – not valid for shipping</div>' if prova else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(titolo)} {e(numero)}</title><style>
@page{{size:A4;margin:10mm}}body{{font:10.5px/1.35 Helvetica,Arial,sans-serif;color:#111;margin:0 auto;max-width:190mm;padding:8px}}
header{{display:flex;align-items:center;gap:12px;border-bottom:3px solid #123a6b;padding-bottom:8px}}header img{{height:46px}}
h1{{margin:0;font-size:21px;color:#123a6b;letter-spacing:.5px}}.n{{margin-left:auto;text-align:right}}.n b{{font-size:20px;display:block}}
.ind{{font-size:9px;color:#555;margin:4px 0 8px}}.campi{{display:grid;grid-template-columns:1fr 1fr 1fr;border-top:1px solid #aaa;border-left:1px solid #aaa}}
.campi div{{border-right:1px solid #aaa;border-bottom:1px solid #aaa;padding:3px 6px}}.campi span{{display:block;font-size:8.5px;color:#555;text-transform:uppercase}}
h2{{font-size:12px;color:#123a6b;margin:12px 0 4px}}table{{width:100%;border-collapse:collapse}}th,td{{border:1px solid #aaa;padding:2px 4px;text-align:left;vertical-align:top}}
th{{background:#e8eef6;font-size:9px;-webkit-print-color-adjust:exact;print-color-adjust:exact}}tr{{break-inside:avoid}}thead{{display:table-header-group}}
.test{{border:2px solid #b00;color:#b00;font-weight:bold;text-align:center;padding:4px;margin:6px 0}}
.firme{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;margin-top:14px;break-inside:avoid}}.firme div{{border:1px solid #aaa;height:46px;padding:3px 6px;font-size:9px;color:#555}}
button{{font:14px Helvetica;padding:8px 16px;margin-bottom:8px}}@media print{{button{{display:none}}body{{padding:0}}}}</style></head><body>
<button onclick="print()">Print / Save as PDF</button>
<header><img src="/design/logo/siciet-mark.png" alt="SICIET"><h1>{e(titolo)}</h1><div class="n"><span>No.</span><b>{e(numero)}</b></div></header>
<div class="ind">SICIET · {INDIRIZZO}</div>{test}<div class="campi">{cc}</div>{corpo}
<div class="firme"><div>Prepared by (name, date, signature)</div><div>Checked by</div><div>Received by</div></div></body></html>"""


def intestazione(stato, ordini):
    unico = lambda k: ", ".join(dict.fromkeys(str(o.get(k, "")).strip() for o in ordini if str(o.get(k, "")).strip()))
    campi = []
    cliente = str(stato.get("cliente", "")).strip()
    if cliente and "nuovo pignone" not in cliente.lower():
        campi += [("Customer", cliente), ("Customer order ref.", unico("po_cliente"))]
    campi += [("End client", "Nuovo Pignone – Baker Hughes"), ("SICIET job", stato["commessa"]),
              ("NP PO number / line", ", ".join(f"{o.get('po')} / {o.get('linea')}" for o in ordini)),
              ("Material code", unico("item_code")), ("Item description", unico("item_desc")),
              ("NP project / job", unico("job")), ("LISL reference", ", ".join(f"{o.get('po')}_{o.get('linea')}" for o in ordini)),
              ("Supplier (NP code)", f"{unico('fornitore_nome')} ({unico('fornitore_codice') or '—'})"),
              ("Ship to", unico("destinazione")), ("Date", time.strftime("%d/%m/%Y"))]
    return campi


def tabella_righe(stato, lista, pezzi, con_pallet):
    ordini = {o["id"]: o for o in stato["ordini"]}
    teste = ["Pos."] + (["Pallet"] if con_pallet else []) + ["Drawing", "Mark / Tag", "Description", "Dimensions", "Material",
                                                             "Circuit", "Q.ty", "Of total", "Unit", "Kg*", "Item code"]
    corpo, n = [], 0
    for p in lista:
        for r in p["righe"]:
            o = ordini[r.get("ordine") or p["ordine"]]
            v = pezzi.get(r["codice"], {})
            n += 1
            q = num(r["qta"])
            rif = "_".join(x for x in (o.get("item_code", ""), o.get("disegno", ""), r["codice"]) if x)
            celle = [n] + ([p.get("numero") or "Loose"] if con_pallet else []) + [o.get("disegno"), r["codice"], v.get("desc_en"), v.get("misure"),
                     v.get("mat_en"), v.get("circuito"), f"{q:g}", f"{v['qta']:g}" if v.get("qta") else "", {"pz": "pcs", "nr": "pcs", "ml": "m", "rotoli": "rolls"}.get(v.get("um"), v.get("um")), f"{v['peso'] * q:.1f}" if v.get("peso") else "", rif]
            corpo.append("<tr>" + "".join(f"<td>{e(c)}</td>" for c in celle) + "</tr>")
    return ("<table><thead><tr>" + "".join(f"<th>{t}</th>" for t in teste) + "</tr></thead><tbody>" + "".join(corpo)
            + "</tbody></table><div style='font-size:8.5px'>* theoretical weight, where available</div>")


def content_list(stato, ident, pezzi):
    p = next(x for x in stato["pallet"] if x["id"] == ident)
    o = next(x for x in stato["ordini"] if x["id"] == p["ordine"])
    c = next((x for x in stato["container"] if x["id"] == p.get("container")), {})
    netto, mancano = pesi(p, pezzi)
    campi = intestazione(stato, [o]) + [("Package type", p.get("tipo")), ("Dimensions L×W×H (mm)", misure(p)),
        ("Gross weight (kg)", p.get("lordo")), ("Tare (kg)", p.get("tara")), ("Theoretical net weight (kg)", teorico(netto, mancano)),
        ("Items / quantity", f"{len(p['righe'])} / {sum(num(r['qta']) for r in p['righe']):g}"),
        ("SICIET container No.", c.get("numero")), ("Container ID (printed)", c.get("sigla")), ("Packing List No.", c.get("pl"))]
    return foglio("CONTENT LIST", p["numero"], campi, "<h2>Content</h2>" + tabella_righe(stato, [p], pezzi, False), stato.get("prova"))


def packing_list(stato, ident, pezzi):
    c = next(x for x in stato["container"] if x["id"] == ident)
    lista = [p for p in stato["pallet"] if p.get("container") == ident]
    sfusi = c.get("righe", [])
    presenti = {p["ordine"] for p in lista} | {r["ordine"] for r in sfusi}
    ordini = [o for o in stato["ordini"] if o["id"] in presenti]
    lordo = sum(num(p.get("lordo")) for p in lista)
    senza = sum(1 for p in lista if not num(p.get("lordo")))
    netto_sfusi, mancano_sfusi = pesi({"righe": sfusi}, pezzi)
    campi = intestazione(stato, ordini) + [("SICIET container No.", c.get("numero")), ("Container ID (printed)", c.get("sigla")), ("External dim. L×W×H (mm)", misure(c)),
        ("Container tare (kg)", c.get("tara")),
        ("Max gross / payload (kg)", f"{c.get('max')} / {c.get('portata')}" if c.get("max") else ""),
        ("ISO type / next CSC", f"{c.get('iso')} / {c.get('csc')}" if c.get("iso") else ""), ("Pallets gross weight (kg)", f"{lordo:g}" + (f" ({senza} not weighed)" if senza else "") if lista else ""),
        ("Loose items theoretical weight (kg)", teorico(netto_sfusi, mancano_sfusi) if sfusi else ""),
        ("Total weight (kg)", f"{lordo + netto_sfusi + num(c.get('tara')):g} (loose items theoretical)" if sfusi and not senza and not mancano_sfusi and num(c.get("tara"))
         else f"{lordo + num(c.get('tara')):g}" if not sfusi and not senza and num(c.get("tara")) else ""),
        ("Pallets", len(lista)), ("Loose items", f"{sum(num(r['qta']) for r in sfusi):g}"), ("SICIET seal No.", c.get("sigillo")), ("Carrier seal No.", c.get("sigillo2")),
        ("Carrier / truck", c.get("vettore")), ("Loading date", "/".join(reversed(str(c.get("data", "")).split("-"))))]
    riepilogo = "".join(f"<tr><td>{n}</td><td>{e(p['numero'])}</td><td>{e(p.get('tipo'))}</td><td>{e(misure(p))}</td><td>{e(p.get('tara'))}</td>"
                        f"<td>{e(p.get('lordo'))}</td><td>{e(teorico(*pesi(p, pezzi)))}</td><td>{len(p['righe'])}</td></tr>" for n, p in enumerate(lista, 1))
    corpo = ("<h2>Packages</h2><table><thead><tr><th>#</th><th>Pallet No.</th><th>Type</th><th>L×W×H (mm)</th><th>Tare kg</th>"
             f"<th>Gross kg</th><th>Theoretical net kg</th><th>Items</th></tr></thead><tbody>{riepilogo}</tbody></table>"
             "<h2>Detailed content</h2>" + tabella_righe(stato, lista + ([{"righe": sfusi}] if sfusi else []), pezzi, True))
    return foglio("PACKING LIST", c.get("pl"), campi, corpo, stato.get("prova"))
