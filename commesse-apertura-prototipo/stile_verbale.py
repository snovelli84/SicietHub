import copy, re, sys, zipfile
from xml.dom import minidom

BLU, LINEA, FONDO = "1F4E8C", "C3CFDC", "EAF1F8"
z = zipfile.ZipFile("orig.docx")
d = minidom.parseString(z.read("word/document.xml"))
tab = d.getElementsByTagName("w:tbl")[0]
rows = tab.getElementsByTagName("w:tr")[:]
figli = lambda n, t: [x for x in n.childNodes if x.nodeType == 1 and x.tagName == t]
ORDINE_TC = "cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection tcFitText vAlign hideMark".split()
ORDINE_R = "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid vanish webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs em lang eastAsianLayout specVanish oMath".split()


def el(tag, **a):
    e = d.createElement("w:" + tag)
    for k, v in a.items():
        e.setAttribute("w:" + k, str(v))
    return e


def metti(padre, nuovo, ordine):
    """Sostituisce o inserisce rispettando l'ordine richiesto da Word."""
    for x in figli(padre, nuovo.tagName):
        padre.removeChild(x)
    pos = ordine.index(nuovo.tagName[2:])
    for x in padre.childNodes:
        if x.nodeType == 1 and x.tagName[2:] in ordine and ordine.index(x.tagName[2:]) > pos:
            return padre.insertBefore(nuovo, x)
    return padre.appendChild(nuovo)


def tcpr(c):
    return figli(c, "w:tcPr")[0]


def bordi(c, **lati):
    b = el("tcBorders")
    for lato in ("top", "left", "bottom", "right"):
        v = lati.get(lato, (6, LINEA))
        b.appendChild(el(lato, val="nil") if v is None else el(lato, val="single", sz=v[0], space=0, color=v[1]))
    metti(tcpr(c), b, ORDINE_TC)


def stile(r, colore=None, punti=None, grassetto=None, maiuscolo=False):
    p = figli(r, "w:rPr")
    p = p[0] if p else r.insertBefore(el("rPr"), r.firstChild)
    if grassetto is not None:
        for t in ("b", "bCs"):
            metti(p, el(t) if grassetto else el(t, val=0), ORDINE_R)
    if maiuscolo:
        metti(p, el("caps"), ORDINE_R)
    if colore:
        metti(p, el("color", val=colore), ORDINE_R)
    if punti:
        for t in ("sz", "szCs"):
            metti(p, el(t, val=int(punti * 2)), ORDINE_R)


testo = lambda r: "".join(t.firstChild.data for t in figli(r, "w:t") if t.firstChild)

# tutte le celle: linee leggere, fondo bianco, un po' di margine, testo centrato in altezza
for j, riga in enumerate(rows):
    for c in figli(riga, "w:tc"):
        bordi(c)
        metti(tcpr(c), el("shd", val="clear", color="auto", fill="FFFFFF"), ORDINE_TC)
        m = el("tcMar")
        for lato in ("left", "right"):
            m.appendChild(el(lato, w=130, type="dxa"))
        metti(tcpr(c), m, ORDINE_TC)
        if j not in (2, 3, 25):
            metti(tcpr(c), el("vAlign", val="center"), ORDINE_TC)
for c in figli(rows[0], "w:tc"):
    bordi(c, top=(20, BLU))
for riga in (rows[4], rows[22]):                       # intestazioni di colonna
    for c in figli(riga, "w:tc"):
        metti(tcpr(c), el("shd", val="clear", color="auto", fill=FONDO), ORDINE_TC)
        for r in c.getElementsByTagName("w:r"):
            stile(r, BLU, 8.5, True, True)
for j in (2, 3, 20, 23, 25):                           # etichette piccole in blu
    for c in figli(rows[j], "w:tc"):
        for r in c.getElementsByTagName("w:r"):
            s = testo(r)
            if s.strip() and "{{" not in s:
                if j != 23:
                    stile(r, BLU, 8.5, True, True)
            elif "{{" in s and j in (2, 3, 20, 25):    # il valore va a capo sotto l'etichetta
                t = figli(r, "w:t")[0]
                t.firstChild.data = s.lstrip()
                r.insertBefore(el("br"), t)
                stile(r, punti=12 if j in (2, 3) else 11, grassetto=False)
            elif s and not s.strip() and j in (3, 25):
                figli(r, "w:t")[0].firstChild.data = ""
for r in figli(rows[0], "w:tc")[1].getElementsByTagName("w:r"):
    stile(r, BLU, grassetto=True)
for r in figli(rows[23], "w:tc")[0].getElementsByTagName("w:r"):
    stile(r, BLU, grassetto=True)
# dodici righe vuote in fondo ne bastano otto: i distacchi fra i riquadri prendono spazio
varianti = figli(figli(rows[25], "w:tc")[0], "w:p")
for p in varianti[-4:]:
    p.parentNode.removeChild(p)


def stacco(riga):
    """Trasforma una riga a cella unica in uno spazio bianco fra due riquadri."""
    trpr = figli(riga, "w:trPr")
    trpr = trpr[0] if trpr else riga.insertBefore(el("trPr"), figli(riga, "w:tc")[0])
    for x in figli(trpr, "w:trHeight"):
        trpr.removeChild(x)
    trpr.appendChild(el("trHeight", val=120, hRule="exact"))
    c = figli(riga, "w:tc")[0]
    bordi(c, left=None, right=None)
    for p in figli(c, "w:p"):
        c.removeChild(p)
    p = c.appendChild(d.createElement("w:p"))
    pp = p.appendChild(el("pPr"))
    pp.appendChild(el("spacing", before=0, after=0, line=120, lineRule="exact"))
    pp.appendChild(el("rPr")).appendChild(el("sz", val=2))


for j in (19, 21):
    stacco(rows[j])
for prima in (2, 3, 4, 25):
    nuova = rows[19].cloneNode(True)
    for n in [nuova, *nuova.getElementsByTagName("*")]:     # identificativi di riga e paragrafo non vanno duplicati
        for a in ("w14:paraId", "w14:textId"):
            if n.hasAttribute(a):
                n.removeAttribute(a)
    tab.insertBefore(nuova, rows[prima])
xml = d.toxml(encoding="UTF-8")
with zipfile.ZipFile("Verbale-apertura-commessa.docx", "w", zipfile.ZIP_DEFLATED) as o:
    for i in z.infolist():
        o.writestr(i.filename, xml if i.filename == "word/document.xml" else z.read(i.filename))
# prova compilata, con i dati di S2056
dati = dict(REV="0", DATA="04/12/2026", CLIENTE="IMPRESA CARLO POGGI SRL", DESCRIZIONE="FORNITURA NUOVO IMPIANTO FV DA 10,8 kWh",
            D1_TIPO="Offerta", D1_DATA="31/07/2026", D1_NUM="26/00162 Rev. 2", D1_NOTE="Allegata", D2_TIPO="Lettera d'incarico",
            D2_DATA="04/11/2026", D2_NUM="PP/405/2026", D2_NOTE="Allegata", RESP_OFFERTA="Rossano Collantoni", COMMESSA="S2056", CAPO="ALDO MOTTOLA")
originali = set(re.findall(r"\{\{\w+\}\}", z.read("word/document.xml").decode()))
s = xml.decode()
print("segnaposto", len(set(re.findall(r"\{\{\w+\}\}", s))), "originali", len(originali), "persi", originali - set(re.findall(r"\{\{\w+\}\}", s)))
s = re.sub(r"\{\{(\w+)\}\}", lambda m: dati.get(m[1], "").replace("'", "&apos;"), s)
with zipfile.ZipFile("Verbale-prova-S2056.docx", "w", zipfile.ZIP_DEFLATED) as o:
    for i in z.infolist():
        o.writestr(i.filename, s.encode() if i.filename == "word/document.xml" else z.read(i.filename))
minidom.parseString(s.encode())
