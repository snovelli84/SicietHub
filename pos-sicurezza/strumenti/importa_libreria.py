"""Importa la libreria delle fasi/rischi dal Word «VALUTAZIONE RISCHI PER FASI DI LAVORO» e le procedure dal modello POS.
Uso: python3 -I importa_libreria.py <rischi.docx> <modello.docx> <uscita.json>"""
import json, re, sys, zipfile
import xml.etree.ElementTree as ET
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

def testo(p):
    return "".join((n.text or "") if n.tag == W + "t" else ("\t" if n.tag == W + "tab" else "") for n in p.iter()).strip()

def corpo(path):
    return ET.fromstring(zipfile.ZipFile(path).read("word/document.xml")).find(W + "body")

def cella(tc):
    return [t for t in (testo(p) for p in tc.iter(W + "p")) if t]

def tabelle(path):
    out = []
    for tbl in corpo(path).iter(W + "tbl"):
        out.append([[cella(tc) for tc in tr.findall(W + "tc")] for tr in tbl.findall(W + "tr")])
    return out

PD = re.compile(r"P\s*x\s*D\s*=\s*(\d)\s*x\s*(\d)\s*=\s*(\d+)")

def rischio(par):
    s = " ".join(par)
    m = PD.search(s)
    nome = re.sub(r"\s+", " ", s[:m.start()] if m else s).strip(" ./")
    return nome, (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else (None, None, None)

def fasi(path):
    lib = []
    for t in tabelle(path):
        if not t or len(t[0]) < 1: continue
        par = [re.sub(r"\s+", " ", x).strip(" /") for x in t[0][0]]
        sigla, descr = (par[0], " ".join(par[1:])) if par else ("", "")
        righe, attivita = [], ""
        for r in t[2:]:                                     # t[1] è l'intestazione
            if len(r) < 4: continue
            if r[0]: attivita = " ".join(r[0])
            nome, (p, d, v) = rischio(r[1])
            righe.append(dict(attivita=attivita, rischio=nome, P=p, D=d, valore=v, misure_impresa=r[2], misure_lavoratori=r[3]))
        lib.append(dict(id=re.sub(r"\W+", "-", " ".join(descr.lower().split()[:5])).strip("-") or re.sub(r"\W+", "-", sigla.lower()).strip("-"), fase=sigla, descrizione=descr, righe=righe, origine="Valutazione rischi per fasi di lavoro (Word)"))
    return lib

def procedure(path):
    """Dal modello: procedure complete (titoli in maiuscolo seguiti dai paragrafi) per spazio confinato ecc."""
    par = [testo(p) for p in corpo(path).iter(W + "p")]
    par = [x for x in par if x]
    out, i = [], 0
    def blocco(inizio, fine, titolo):
        a = next((k for k, x in enumerate(par) if x.startswith(inizio)), None)
        if a is None: return
        b = next((k for k in range(a + 1, len(par)) if par[k].startswith(fine)), len(par))
        out.append(dict(id=re.sub(r"\W+", "-", titolo.lower()).strip("-"), titolo=titolo, paragrafi=par[a:b]))
    blocco("Procedura di emergenza per siti operativi esterni", "Procedura di intervento su impianti elettrici", "Procedura di emergenza per siti operativi esterni")
    blocco("Procedura di intervento su impianti elettrici", "10. ELENCO DEI DISPOSITIVI", "Procedura di intervento su impianti elettrici")
    blocco("PROCEDURA:", "13. FORMALIZZAZIONE", "Procedura per il lavoro in spazio confinato")
    return out

if __name__ == "__main__":
    rischi, modello, dest = sys.argv[1:4]
    lib = dict(versione=1, fasi=fasi(rischi), procedure=procedure(modello))
    json.dump(lib, open(dest, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for f in lib["fasi"]: print(f"{f['fase'][:40]:40} | {len(f['righe'])} righe | {f['descrizione'][:70]}")
    for p in lib["procedure"]: print("procedura:", p["titolo"], len(p["paragrafi"]), "paragrafi")
