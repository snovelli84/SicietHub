"""Generazione dei documenti Word del POS partendo dai Word veri dei colleghi (cartella modelli/): si sostituiscono i testi della commessa,
si riempiono le tabelle e, per l'Allegato 1, il diagramma dell'organigramma diventa un'immagine. Niente librerie esterne: si lavora sull'XML."""
import io
import re
import zipfile
from datetime import date
from html import escape
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import persone
from .db import CFG, RADICE

MODELLI = RADICE / "modelli"
W_T = re.compile(r"(<w:t(?: [^>]*)?>)([^<]*)(</w:t>)")
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
FONT_B = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"


# ---------- utilità di testo ------------------------------------------------------------------------------------------------------------------------

def titolo_nome(s):
    """BONI UVA LAPO -> Boni Uva Lapo (anche D'ORSI -> D'Orsi)."""
    return " ".join(p[:1].upper() + p[1:].lower() if "'" not in p else "'".join(x[:1].upper() + x[1:].lower() for x in p.split("'")) for p in (s or "").split())


def data_it(iso, corta=False):
    if not iso:
        return ""
    a, m, g = iso[:4], iso[5:7], iso[8:10]
    return f"{g}/{m}/{a[2:] if corta else a}"


def titolo_pos(dati):
    """«POS S-2060 ING.FERRARI REALIZZAZIONE IMPIANTO ELETTRICO» dal nome del documento (senza la revisione)."""
    t = (dati.get("cantiere", {}).get("documento") or "").replace("_", " ")
    t = re.sub(r"\s*Rev\.?\s*\d+\s*$", "", t, flags=re.I).strip()
    return t


def sostituisci_in_paragrafo(par, vecchio, nuovo):
    """Sostituisce un testo anche se Word lo ha spezzato in più run (<w:t>), senza toccare formattazione e tabulazioni."""
    nodi = list(W_T.finditer(par))
    testo = "".join(m.group(2) for m in nodi)
    i = testo.find(escape(vecchio, quote=False))
    if i < 0:
        return par, False
    j = i + len(escape(vecchio, quote=False))
    out, pos, messo = [], 0, False
    for m in nodi:
        a, b = pos, pos + len(m.group(2))
        pos = b
        s = m.group(2)
        if b <= i or a >= j:
            out.append((m.start(), m.end(), m.group(0)))
            continue
        pre, post = s[:max(0, i - a)], s[max(0, j - a):] if j < b else ""
        nuovo_t = pre + (escape(nuovo, quote=False) if not messo else "") + post
        messo = True
        tag = m.group(1) if 'xml:space="preserve"' in m.group(1) else m.group(1).replace("<w:t>", '<w:t xml:space="preserve">')
        out.append((m.start(), m.end(), tag + nuovo_t + m.group(3)))
    res, ultimo = [], 0
    for s0, e0, rep in out:
        res.append(par[ultimo:s0]); res.append(rep); ultimo = e0
    res.append(par[ultimo:])
    return "".join(res), True


def sostituisci_nel_documento(xml, vecchio, nuovo, fuori_tabelle=True):
    """Applica la sostituzione paragrafo per paragrafo (le tabelle si trattano a parte)."""
    def f(m):
        return sostituisci_in_paragrafo(m.group(0), vecchio, nuovo)[0]
    return re.sub(r"<w:p[ >].*?</w:p>", f, xml, flags=re.S)


def testo_cella(tc):
    return "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", tc))


def cella_con_testo(tc, testo):
    """Ricostruisce la cella mantenendo bordi, allineamento e carattere della prima riga; il testo può avere righe (\\n)."""
    tcpr = re.search(r"<w:tcPr>.*?</w:tcPr>", tc, re.S)
    ppr = re.search(r"<w:pPr>.*?</w:pPr>", tc, re.S)
    rpr = re.search(r"<w:r[ >].*?(<w:rPr>.*?</w:rPr>)", tc, re.S) or re.search(r"<w:pPr>.*?(<w:rPr>.*?</w:rPr>)</w:pPr>", tc, re.S)
    righe = (testo or "").split("\n")
    corpo = "".join(f'<w:p>{ppr.group(0) if ppr else ""}<w:r>{rpr.group(1) if rpr else ""}<w:t xml:space="preserve">{escape(r, quote=False)}</w:t></w:r></w:p>' for r in righe)
    return f'<w:tc>{tcpr.group(0) if tcpr else ""}{corpo}</w:tc>'


def pulisci_id(riga):
    """Le righe copiate non devono avere gli identificatori di paragrafo/riga duplicati."""
    return re.sub(r' w14:(paraId|textId)="[0-9A-F]+"', "", riga)


def riempi_tabella(tbl, righe, minimo=0):
    """tbl = XML di una tabella; righe = lista di liste di testi (una per cella). Intestazione e stile restano quelli del modello:
    prima riga dati, righe centrali e ultima riga si prendono dalle corrispondenti del modello."""
    tr = re.findall(r"<w:tr[ >].*?</w:tr>", tbl, re.S)
    intest, dati = tr[0], tr[1:]
    if not dati:
        return tbl
    righe = list(righe)
    ncol = len(re.findall(r"<w:tc>", dati[0]))
    while len(righe) < minimo:
        righe.append([str(len(righe) + 1)] + [""] * (ncol - 1))
    nuove = []
    for k, vals in enumerate(righe):
        modello = dati[0] if k == 0 else dati[-1] if k == len(righe) - 1 and len(dati) > 1 else dati[min(1, len(dati) - 1)]
        celle = re.findall(r"<w:tc>.*?</w:tc>", modello, re.S)
        testa = re.match(r"<w:tr[^>]*>(?:<w:trPr>.*?</w:trPr>)?", modello, re.S).group(0)
        nuove.append(pulisci_id(testa) + "".join(cella_con_testo(c, vals[i] if i < len(vals) else "") for i, c in enumerate(celle)) + "</w:tr>")
    inizio = tbl.index(tr[0])
    fine = tbl.rindex(tr[-1]) + len(tr[-1])
    return tbl[:inizio] + intest + "".join(nuove) + tbl[fine:]


# ---------- pacchetto docx --------------------------------------------------------------------------------------------------------------------------

def _leggi(modello):
    with zipfile.ZipFile(MODELLI / modello) as z:
        return {n: z.read(n) for n in z.namelist()}


def _scrivi(parti):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        ordine = ["[Content_Types].xml"] + [n for n in parti if n != "[Content_Types].xml"]
        for n in ordine:
            z.writestr(n, parti[n])
    return buf.getvalue()


def _controlla(parti, codice):
    """Nessun riferimento alla commessa del modello deve rimanere."""
    avanzi = [n for n, b in parti.items() if n.endswith(".xml") and re.search(rb"S-?2060|PICCIOLINI|2060", b) and n != "word/document.xml"]
    return avanzi


# ---------- organigramma (immagine) ----------------------------------------------------------------------------------------------------------------

def organigramma(dati, lavoratori):
    az = CFG["azienda"]
    from .modello import ha_ruolo
    def nomi(ruolo):
        out = []
        for l in lavoratori:
            if ha_ruolo(l, ruolo):
                out.append(titolo_nome(l["dati"]["nome"] if l.get("trovato") else l["nome"]))
        return out
    resp = (dati.get("cantiere") or {}).get("responsabile_commessa", "")
    p = persone.per_nome(resp) if resp else None
    return dict(datore=az.get("organigramma_datore", "Vincenzo Picciolini"), medico=az.get("organigramma_medico", "Dino Andriani"),
                rspp=az.get("organigramma_rspp", "Marcello Mancini"), rls=az.get("organigramma_rls", "Morini Daniele"),
                responsabile=titolo_nome(f'{p["cognome"]} {p["nome"]}') if p else titolo_nome(resp),
                preposti=nomi("preposto"), antincendio=nomi("antincendio"), primo_soccorso=nomi("primo_soccorso"))


def organigramma_png(org):
    """Disegna l'organigramma come nei POS: caselle blu, datore in alto, due coppie ai lati della linea centrale, tre caselle in basso."""
    S = 3                                                       # fattore di scala per una buona nitidezza
    Wd, Hd = 640 * S, 560 * S
    img = Image.new("RGB", (Wd, Hd), "white")
    d = ImageDraw.Draw(img)
    blu, linea = (79, 129, 189), (56, 93, 138)
    ft = lambda n, b=False: ImageFont.truetype(FONT_B if b else FONT, n * S)

    def testo_a_capo(txt, font, larg):
        righe, cur = [], ""
        for w in txt.split():
            prova = (cur + " " + w).strip()
            if d.textlength(prova, font=font) <= larg or not cur:
                cur = prova
            else:
                righe.append(cur); cur = w
        return righe + ([cur] if cur else [])

    def casella(cx, y, w, titolo, sotto, h_min=60):
        f1, f2 = ft(12, True), ft(11)
        r1 = testo_a_capo(titolo, f1, (w - 14) * S)
        r2 = testo_a_capo(sotto, f2, (w - 14) * S) if sotto else []
        h = max(h_min, 14 + 15 * len(r1) + 14 * len(r2) + 8)
        x0, y0 = (cx - w / 2) * S, y * S
        d.rectangle([x0, y0, x0 + w * S, y0 + h * S], fill=blu, outline=(255, 255, 255))
        yy = y0 + 9 * S
        for r in r1:
            d.text((cx * S - d.textlength(r, font=f1) / 2, yy), r, font=f1, fill="white"); yy += 15 * S
        for r in r2:
            d.text((cx * S - d.textlength(r, font=f2) / 2, yy), r, font=f2, fill="white"); yy += 14 * S
        return y + h

    cx = 320
    fine_datore = casella(cx, 15, 130, "Datore di lavoro", org["datore"], 55)
    y1 = fine_datore + 20
    # linea centrale e quattro caselle ai lati
    fm = casella(cx - 105, y1, 140, "Medico Competente (M.C.)", org["medico"])
    fr = casella(cx + 105, y1, 175, "Responsabile del Servizio di Prevenzione e Protezione (R.S.P.P.)", org["rspp"])
    y2 = max(fm, fr) + 15
    fl = casella(cx - 105, y2, 140, "Rappresentante dei Lavoratori per la Sicurezza (R.L.S.)", org["rls"])
    fc = casella(cx + 105, y2, 175, "Responsabile di commessa", org["responsabile"])
    y3 = max(fl, fc) + 40
    # tre caselle in basso
    cols = [(110, "Preposti", ", ".join(org["preposti"])), (320, "Addetti Antincendio e gestione emergenze", ", ".join(org["antincendio"])),
            (530, "Addetti Primo Soccorso", ", ".join(org["primo_soccorso"]))]
    fb = [casella(x, y3, 190, t, s, 125) for x, t, s in cols]
    ybar = y3 - 20
    L = 2 * S
    d.line([cx * S, fine_datore * S, cx * S, ybar * S], fill=linea, width=L)
    for yy in (y1 + 25, y2 + 25):
        d.line([(cx - 35) * S, yy * S, (cx + 18) * S, yy * S], fill=linea, width=L)
    d.line([cols[0][0] * S, ybar * S, cols[-1][0] * S, ybar * S], fill=linea, width=L)
    for x, _, _ in cols:
        d.line([x * S, ybar * S, x * S, y3 * S], fill=linea, width=L)
    img = img.crop((0, 0, Wd, int((max(fb) + 12) * S)))
    buf = io.BytesIO(); img.save(buf, "PNG", optimize=True)
    return buf.getvalue(), img.size


# ---------- documenti -------------------------------------------------------------------------------------------------------------------------------

def _sostituzioni_comuni(xml, dati, vecchio_titolo, vecchia_data):
    xml = sostituisci_nel_documento(xml, vecchio_titolo, titolo_pos(dati))
    xml = sostituisci_nel_documento(xml, vecchia_data, data_it(dati["cantiere"].get("data") or date.today().isoformat()))
    return xml


def allegato1(dati, lavoratori):
    parti = _leggi("Allegato_1.docx")
    xml = parti["word/document.xml"].decode("utf-8")
    xml = _sostituzioni_comuni(xml, dati, "POS S-2060 ING.FERRARI REALIZZAZIONE IMPIANTO ELETTRICO", "15/12/2026")
    png, (w, h) = organigramma_png(organigramma(dati, lavoratori))
    cx = 6336030
    cy = int(cx * h / w)
    xml = re.sub(r'(<wp:extent cx=")\d+(" cy=")\d+(")(?=(?:(?!</wp:inline>).)*dgm:relIds)', lambda m: f"{m.group(1)}{cx}{m.group(2)}{cy}{m.group(3)}", xml, count=1, flags=re.S)
    pic = (f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
           f'<pic:nvPicPr><pic:cNvPr id="900" name="Organigramma"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rIdOrgImg" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>'
           f'<a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData>')
    xml, n = re.subn(r'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram">.*?</a:graphicData>', lambda m: pic, xml, count=1, flags=re.S)
    assert n == 1, "diagramma non trovato nel modello"
    parti["word/document.xml"] = xml.encode("utf-8")
    parti["word/media/organigramma.png"] = png
    rels = parti["word/_rels/document.xml.rels"].decode("utf-8")
    rels = re.sub(r'<Relationship [^>]*Type="[^"]*/diagram(?:Data|Layout|QuickStyle|Colors|Drawing)"[^>]*/>', "", rels)
    rels = re.sub(r'<Relationship [^>]*Target="diagrams/[^"]*"[^>]*/>', "", rels)
    rels = rels.replace("</Relationships>", '<Relationship Id="rIdOrgImg" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/organigramma.png"/></Relationships>')
    parti["word/_rels/document.xml.rels"] = rels.encode("utf-8")
    ct = parti["[Content_Types].xml"].decode("utf-8")
    ct = re.sub(r'<Override [^>]*PartName="/word/diagrams/[^"]*"[^>]*/>', "", ct)
    parti["[Content_Types].xml"] = ct.encode("utf-8")
    for n_ in [k for k in parti if k.startswith("word/diagrams/")]:
        del parti[n_]
    return _scrivi(parti)


def righe_lavoratori(dati, lavoratori):
    escl = set(dati.get("sigle_escluse") or [])
    out = []
    for i, l in enumerate(lavoratori, 1):
        s = l.get("dati") or {}
        sigle = [x for x in s.get("sigle", []) if ("DPI3" if x.startswith("DPI3") else x) not in escl]
        per = l.get("periodicita_effettiva") or ""
        controllo = f'{data_it(s.get("visita"))}{" " + per if per and s.get("visita") else ""}' if s else ""
        out.append([str(i), titolo_nome(s["nome"] if s else l["nome"]), data_it(s.get("assunzione"), True) if s else "",
                    l.get("qualifica") or s.get("qualifica", ""), controllo, l.get("fase", ""), ", ".join(sigle), ""])
    return out


def allegato2(dati, lavoratori):
    parti = _leggi("Allegato_2.docx")
    xml = parti["word/document.xml"].decode("utf-8")
    xml = _sostituzioni_comuni(xml, dati, "POS S-2060 ING.FERRARI REALIZZAZIONE IMPIANTO ELETTRICO", "15/12/2026")
    tbl = re.search(r"<w:tbl>.*?</w:tbl>", xml, re.S).group(0)
    xml = xml.replace(tbl, riempi_tabella(tbl, righe_lavoratori(dati, lavoratori), 1))
    parti["word/document.xml"] = xml.encode("utf-8")
    return _scrivi(parti)


def allegato3(dati, mezzi, attrezzature):
    from .archivi import leggi
    parti = _leggi("Allegato_3.docx")
    xml = parti["word/document.xml"].decode("utf-8")
    xml = _sostituzioni_comuni(xml, dati, "POS S-2060 ING.FERRARI REALIZZAZIONE IMPIANTO ELETTRICO", "15/12/2026")
    cat = leggi("mezzi_attrezzature.json")
    scelte_m = [m for m in cat["mezzi"] if m["id"] in set(dati.get("mezzi") or [])]
    scelte_a = [a for a in cat["attrezzature"] if a["id"] in set(dati.get("attrezzature") or [])]
    ce = lambda x: "X" if x.get("ce") else ""
    proprie = [a for a in scelte_a if a["tipo"] == "Attrezzatura"]
    opere = [a for a in scelte_a if a["tipo"] == "Opera provvisionale"]
    noleggio = [a for a in scelte_a if a["tipo"] == "A noleggio"]
    tab = re.findall(r"<w:tbl>.*?</w:tbl>", xml, re.S)
    t_proprie = riempi_tabella(tab[0], [[str(i), a["descrizione"], a.get("marca", ""), ce(a)] for i, a in enumerate(proprie, 1)] +
                               [[str(len(proprie) + i), m["tipo"], f'{m["descrizione"]} – Targa {m["targa"]}', ce(m)] for i, m in enumerate(scelte_m, 1)], 1)
    t_dotaz = riempi_tabella(tab[1], [], 2)
    t_nol = riempi_tabella(tab[2], [[str(i), a["descrizione"], ce(a)] for i, a in enumerate(noleggio, 1)], 2)
    blocchi = []
    if opere:                                                    # tabella a 3 colonne come quella del noleggio, con l'intestazione delle opere provvisionali
        t_op = riempi_tabella(tab[2], [[str(i), a["descrizione"] + (f' ({a["marca"]})' if a.get("marca") else ""), ce(a)] for i, a in enumerate(opere, 1)], 2)
        t_op = sostituisci_nel_documento(t_op, "ELENCO ATTREZZATURE A NOLEGGIO", "ELENCO OPERE PROVVISIONALI")
        blocchi.append(t_op)
    blocchi += [t_proprie, t_dotaz, t_nol]
    sep = re.search(r"</w:tbl>(.*?)<w:tbl>", xml, re.S).group(1)
    primo, ultimo = xml.index(tab[0]), xml.index(tab[2]) + len(tab[2])
    unito = blocchi[0] + "".join(pulisci_id(sep) + b for b in blocchi[1:])          # il separatore tra le tabelle non deve avere identificatori duplicati
    xml = xml[:primo] + unito + xml[ultimo:]
    parti["word/document.xml"] = xml.encode("utf-8")
    return _scrivi(parti)
