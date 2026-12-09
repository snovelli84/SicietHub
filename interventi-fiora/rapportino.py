"""Relazione di lavoro (Mod. 7.5.3.7 Rev. 2.0 di Acquedotto del Fiora) compilata con i dati del rapporto dal campo, più le foto dell'intervento:
un solo PDF da mandare all'ufficio e a Toniolo e da allegare all'ODL su SAP (non per gli interventi misti)."""
import base64
import html as _h
import mimetypes
from pathlib import Path

import archivio

QUI = Path(__file__).resolve().parent
IMG = QUI / "img"
FOTO_WEB = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
e = _h.escape


def _data_uri(percorso):
    tipo = mimetypes.guess_type(str(percorso))[0] or "image/jpeg"
    return f"data:{tipo};base64," + base64.b64encode(Path(percorso).read_bytes()).decode()


def _dt(d):
    return "/".join(reversed(d.split("-"))) if d else ""


def dati(rapporto_id, db=None):
    with archivio._db(db) as c:
        r = c.execute("SELECT * FROM rapporti WHERE id=?", (rapporto_id,)).fetchone()
        if not r:
            return None
        r = dict(r)
        o = dict(c.execute("SELECT * FROM odl WHERE id=?", (r["odl_id"],)).fetchone())
        foto = [dict(a) for a in c.execute("SELECT * FROM allegati WHERE rapporto_id=? ORDER BY id", (rapporto_id,))]
    return r, o, [f for f in foto if Path(f["nome"]).suffix.lower() in FOTO_WEB]


def pagina(rapporto_id, db=None):
    """HTML completo (modulo + foto), pronto per Chromium."""
    d = dati(rapporto_id, db)
    if not d:
        return None
    r, o, foto = d
    operatori = " - ".join(x for x in (r["caposquadra"], r["secondo_tecnico"]) if x)
    n_op = r["n_operatori"] or (len([x for x in (r["caposquadra"], r["secondo_tecnico"]) if x]) or "")
    esito = lambda nome: "☑" if r["esito"] == nome else "☐"
    righe_vuote = "".join('<tr><td class="art" style="height:6mm"></td><td></td><td class="um"></td><td class="q"></td></tr>' for _ in range(4))
    desc = e(r["attivita"]) + (f"\n\nMateriali: {e(r['materiali'])}" if r["materiali"] else "")
    note = " ".join(x for x in (r["note"],) if x)
    firma = f'<img class="firma" src="{r["firma"]}" alt="">' if r["firma"] else ""
    logo_adf, logo_sic = (_data_uri(IMG / "adf-logo.png"), _data_uri(IMG / "siciet-logo.png"))
    pagine_foto = ""
    for i in range(0, len(foto), 2):
        celle = ""
        for f in foto[i:i + 2]:
            celle += f'<figure><img src="{_data_uri(archivio.DATI / "allegati" / f["file"])}" alt=""><figcaption>{e(f["nome"])}</figcaption></figure>'
        pagine_foto += f'<section class="foto"><h3>Foto dell\'intervento – ODL {e(o["odl"])} – {e(o["comune"])} {e(o["impianto"])} ({i // 2 + 1}/{(len(foto) + 1) // 2})</h3>{celle}</section>'
    return f"""<!doctype html><html lang="it"><meta charset="utf-8"><title>Relazione di lavoro ODL {e(o['odl'])}</title><style>
@page{{size:A4;margin:10mm 12mm}}*{{box-sizing:border-box}}body{{font:10pt/1.3 "Times New Roman",serif;color:#000;margin:0}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #000;padding:3px 5px;vertical-align:top}}
.t0 td{{border:1px solid #000}}.testa td{{text-align:center}}.testa .logo{{width:20%}}.testa img{{height:15mm}}
h2{{font-size:11pt;text-decoration:underline;margin:10px 0 4px}}
.campi{{margin:3px 0;display:flex;gap:8px;flex-wrap:wrap;align-items:baseline}}.campi span{{border-bottom:1px solid #000;min-width:22mm;padding:0 3px;font-family:Arial,sans-serif;font-size:9.5pt}}
.campi b{{font-weight:normal}}
.art{{width:18%}}.um{{width:9%}}.q{{width:9%}}.det{{white-space:pre-wrap;height:68mm;font-family:Arial,sans-serif;font-size:9.5pt}}
.macchine th{{font-size:8.5pt}}.macchine td{{height:8mm}}
.esito{{display:flex;gap:25px;font-size:9pt;margin:6px 0}}.esito i{{font-style:normal;font-size:12pt}}
.firme{{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:4px}}.firme>div{{min-height:22mm}}.firma{{height:16mm}}
.nome{{border-bottom:1px solid #000;min-height:6mm;font-family:Arial,sans-serif;font-size:9.5pt}}
small{{font-size:7.5pt}}
.foto{{page-break-before:always}}.foto h3{{font:bold 11pt Arial;margin:0 0 6px}}figure{{margin:0 0 8px;text-align:center}}
.foto img{{max-width:100%;max-height:118mm;object-fit:contain;border:1px solid #888}}figcaption{{font:8pt Arial;color:#444}}
</style><body>
<table class="testa t0"><tr><td rowspan="2" class="logo"><img src="{logo_adf}" alt=""></td><td><b>MODULISTICA SISTEMA DI GESTIONE AZIENDALE</b></td><td rowspan="2" style="width:22%"><b style="font-size:12pt">Mod. 7.5.3.7</b><br><small>Rev. 2.0 – 31.08.2016</small></td></tr>
<tr><td><b style="font-size:12pt">RELAZIONE DI LAVORO</b><br><small>(da compilare a cura dell'assegnatario)</small></td></tr></table>
<h2>Descrizione Guasto</h2>
<div class="campi"><b>n°</b><span style="min-width:40mm"><b>{e(o['odl'])}</b></span><b>ODA</b><span>{e(o['oda'])}</span><b>Operatore</b><span style="min-width:30mm"></span><b>Tel.</b><span style="min-width:20mm"></span></div>
<div class="campi"><b>Team Leader</b><span style="min-width:40mm"></span><b>Tel.</b><span style="min-width:25mm"></span></div>
<div class="campi"><b>Cod. Imp.to</b><span style="min-width:35mm"></span><b>Loc.</b><span style="min-width:60mm">{e(o['comune'])}</span></div>
<div class="campi"><b>Impianto</b><span style="flex:1">{e(o['impianto'])}</span></div>
<div class="campi"><b>Descrizione:</b><span style="flex:1">{e(o['intervento'])}</span></div>
<h2>Relazione di lavoro</h2>
<div class="campi"><b>Eseguito da</b><img src="{logo_sic}" style="height:8mm" alt=""><b>in data</b><span>{_dt(r['data'])}</span><b>Ora inizio</b><span style="min-width:14mm">{e(r['ora_inizio'])}</span><b>Ora fine</b><span style="min-width:14mm">{e(r['ora_fine'])}</span></div>
<div class="campi"><b>N.</b><span style="min-width:12mm">{n_op}</span><b>operatori</b><span style="min-width:80mm">{e(operatori)}</span><b>Mezzo utilizzato</b><span style="min-width:40mm">{e(r['mezzo'])}</span></div>
<table style="margin-top:6px"><tr><th class="art">Art.</th><th>Descrizione intervento</th><th class="um">U.M.</th><th class="q">Q.tà</th></tr>
<tr><td class="art"></td><td class="det">{desc}</td><td class="um"></td><td class="q"></td></tr>{righe_vuote}</table>
<p style="text-align:center;font-size:7.5pt;margin:2px 0">ATTENZIONE – da compilare in ogni sua parte se vi è ritiro o sostituzione delle macchine per riparazione in officina</p>
<table class="macchine"><tr><th>Macchina</th><th>DDT</th><th>Matr.AdF</th><th>Marca</th><th>Modello</th><th>Peso Kg/Kw/DN/mt</th></tr>
<tr><td>Scorta da installare</td><td></td><td></td><td></td><td></td><td></td></tr><tr><td>Guasta da riparare</td><td></td><td></td><td></td><td></td><td></td></tr></table>
<div style="margin-top:3px"><b style="font-weight:normal">note:</b> <span style="font-family:Arial,sans-serif;font-size:9.5pt">{e(note)}</span><div style="border-bottom:1px solid #000;height:4mm"></div></div>
<h2>Esito Intervento</h2>
<div class="esito"><span><i>{esito('Guasto risolto')}</i> GUASTO RISOLTO</span><span><i>{esito('Necessita ulteriore intervento')}</i> NECESSITA ULTERIORE INTERVENTO</span><span><i>{esito('Rimane da rimontare la macchina')}</i> RIMANE DA RIMONTARE LA MACCHINA</span></div>
<div class="firme"><div>X <b style="font-weight:normal">Ditta</b><div class="nome">{e(r['firmatario'] or operatori)}</div><small>COGNOME NOME LEGGIBILE</small><br>{firma}<br><small>FIRMA</small></div>
<div>X <b style="font-weight:normal">AdF</b><div class="nome"></div><small>COGNOME NOME LEGGIBILE</small><br><br><small>FIRMA</small></div></div>
<p style="text-align:center;font-size:8pt;margin:4px 0">(se non presente l'operatore AdF spuntare la casella e compilare il rigo seguente) ☐</p>
<div style="font-size:8.5pt"><b>Comunicato esito int a Team Leader o Rep. EEMM</b> ______________________ <b>Data</b> _________ <b>Ora</b> _______</div>
{pagine_foto}</body></html>"""


def pdf(rapporto_id, db=None):
    """PDF unico (modulo + foto). Serve Chromium (playwright); senza, None."""
    h = pagina(rapporto_id, db)
    if h is None:
        return None
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            pg = b.new_page()
            pg.set_content(h, wait_until="load")
            return pg.pdf(format="A4", print_background=True, prefer_css_page_size=True)
        finally:
            b.close()


def nome_file(rapporto_id, db=None):
    d = dati(rapporto_id, db)
    return f"Relazione di lavoro ODL {d[1]['odl']} del {_dt(d[0]['data']).replace('/', '-')}.pdf" if d else "Relazione di lavoro.pdf"
