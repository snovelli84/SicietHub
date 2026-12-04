"""Peso e seconda bocca (lati C × D, Ø) dei canali dalla tabella riepilogativa «Tabelle_Database_SS.xlsx».
Non tocca quantità, giunti, misure e morsetti. Uso:  python importa_tabella.py S2040 tabella.xlsx"""
import json
import re
import sys
import zipfile
from xml.etree import ElementTree as T

import deposito as D

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
commessa, percorso = sys.argv[1], sys.argv[2]
assert re.fullmatch(r"[A-Za-z0-9]+", commessa)
z = zipfile.ZipFile(percorso)
comuni = ([''.join(t.text or '' for t in si.iter(M + "t")) for si in T.fromstring(z.read("xl/sharedStrings.xml"))]
          if "xl/sharedStrings.xml" in z.namelist() else [])
dati = {}
for nome in sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/\w+\.xml", n)):
    testa = None
    for riga in T.fromstring(z.read(nome)).iter(M + "row"):
        celle = {}
        for c in riga.findall(M + "c"):
            v = c.find(M + "v")
            x = ("".join(c.itertext()) if c.get("t") == "inlineStr" else "" if v is None
                 else comuni[int(v.text)] if c.get("t") == "s" else v.text)
            celle[re.match("[A-Z]+", c.get("r"))[0]] = (x or "").strip()
        if "Piece code" in celle.values():
            testa = celle
        elif testa and re.match(r"SS-[A-Z]{2}-\d{3}$", celle.get("A", "")):
            r = {testa[k]: celle.get(k, "").replace("—", "") for k in testa}
            dati[r["Piece code"]] = {"peso": round(float(r["Weight (kg)"]), 2) if r["Weight (kg)"] else None,
                                     "bocca2": " × ".join(x for x in (r["Side C"], r["Side D"]) if x),
                                     "diametro": " / ".join(x for x in (r["Ø1"], r["Ø2"]) if x)}
canali = {v["codice"] for v in D.tutto(commessa)["voci"] if v["categoria"] == "Canali"}
(D.DATI / f"tabella-{commessa}.json").write_text(json.dumps(dati, ensure_ascii=False, indent=1))
print(len(dati), "pezzi in tabella,", len(canali & set(dati)), "abbinati,", sorted(canali ^ set(dati)) or "nessuna differenza")
