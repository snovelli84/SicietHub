"""Una pagina = una flange a squadra. Il tag è nel titolo («SS-EX-022b … Flangia_…»); salva un'immagine per flange.
Uso:  python importa_flange.py S2040 Flange.pdf"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import deposito as D

commessa, pdf = sys.argv[1], sys.argv[2]
assert re.fullmatch(r"[A-Za-z0-9]+", commessa)
with tempfile.TemporaryDirectory() as t:
    pagine = Path(t) / "pagine"
    pagine.mkdir()
    subprocess.run(["/usr/bin/swift", str(Path(__file__).with_name("flange.swift")), pdf, str(pagine)], check=True, timeout=900)
    dove = D.DATI / "flange" / commessa
    dove.mkdir(parents=True, exist_ok=True)
    conta = Counter()
    for p in json.loads((Path(t) / "flange.json").read_text()):
        titolo = next((x for x in p["testo"] if re.search("Flangia", x, re.I)), "")
        m = re.match(r"\s*(FC\d+|SS-[A-Z]{2}-\d{3})", titolo)
        if not m:
            print("pagina senza tag:", p["pagina"], titolo)
            continue
        conta[m[1]] += 1
        shutil.copy(pagine / p["file"], dove / f"{m[1]}_{conta[m[1]]}.jpg")
# controllo con l'elenco: tante flange quante estremità «F..» nei giunti del riepilogo
attese = {v["codice"]: len(re.findall(r"F\d\d", v["giunti"])) for v in D.tutto(commessa)["voci"]}
diversi = {t: (attese.get(t, 0), conta[t]) for t in set(conta) | {t for t, n in attese.items() if n} if attese.get(t, 0) != conta[t]}
print(f"{sum(conta.values())} flange per {len(conta)} pezzi; previste dal riepilogo {sum(attese.values())}; differenze {diversi or 'nessuna'}")
