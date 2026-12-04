"""Ritaglia le etichette (4 per pagina) dai PDF «LABELS» e salva un'immagine per tag.
Uso:  python importa_etichette.py S2040 LABELS_*.pdf"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import deposito as D

commessa, pdf = sys.argv[1], sys.argv[2:]
assert re.fullmatch(r"[A-Za-z0-9]+", commessa)
with tempfile.TemporaryDirectory() as t:
    carte = Path(t) / "carte"
    carte.mkdir()
    subprocess.run(["/usr/bin/swift", str(Path(__file__).with_name("etichette.swift")), str(carte), *pdf], check=True, timeout=900)
    voci = json.loads((Path(t) / "carte.json").read_text())
    dove = D.DATI / "etichette" / commessa
    dove.mkdir(parents=True, exist_ok=True)
    trovati = set()
    for c in voci:
        m = re.search(r"SS-?(FR|SU|RE|EX)-?(\d{3})", " ".join(p[0] for p in c["parole"]))
        if not m:
            print("senza tag: pagina", c["pagina"], "riquadro", c["posto"], "del file", pdf[c["fonte"]])
            continue
        tag = f"SS-{m[1]}-{m[2]}"
        if tag in trovati:
            print("ATTENZIONE, tag doppio:", tag)
        trovati.add(tag)
        shutil.copy(carte / c["file"], dove / f"{tag}.jpg")
attesi = {v["codice"] for v in D.tutto(commessa)["voci"] if v["categoria"] == "Canali"}
print(f"{len(trovati)} etichette; canali senza etichetta: {sorted(attesi - trovati)}; etichette senza canale: {sorted(trovati - attesi)}")
