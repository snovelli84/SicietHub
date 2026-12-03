"""Copia tutti i dati di SICIET Energia da Cloudflare all'archivio locale. Su Cloudflare LEGGE soltanto.

Uso:  python copia_da_cloudflare.py                 (password dal Portachiavi, voce «energia-archivio»)
      python copia_da_cloudflare.py --file X.json   (rilegge una copia già scaricata in data/)
Ripetibile: le voci locali con la stessa chiave vengono sostituite (lo storico conserva le precedenti)."""
import argparse
import json
import re
import subprocess
import sys
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

import archivio as A

QUI = Path(__file__).resolve().parent


def indirizzo():
    html = (QUI.parent / "energia/index.html").read_text(encoding="utf-8")
    url = re.search(r'\n  api:"(https://[^"]+)",', html).group(1)
    return url.rstrip("/")


def scarica():
    r = subprocess.run(["security", "find-generic-password", "-s", "energia-archivio", "-w"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("Password non trovata nel Portachiavi (voce «energia-archivio»).")
    req = urllib.request.Request(indirizzo() + "/dati?da=0", headers={"X-Password": r.stdout.rstrip("\n"), "User-Agent": "siciet-copia/1.0"})
    with urllib.request.urlopen(req, timeout=60) as risposta:
        return json.load(risposta)["voci"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    a = ap.parse_args()
    if (QUI / "data" / "passaggio.json").exists():
        sys.exit("Passaggio già fatto: la copia da Cloudflare sovrascriverebbe i dati locali.")
    if a.file:
        voci = json.loads(Path(a.file).read_text(encoding="utf-8"))
    else:
        voci = scarica()
        copia = QUI / "data" / f"cloudflare-{datetime.now():%Y-%m-%d_%H%M}.json"
        copia.parent.mkdir(exist_ok=True)
        copia.write_text(json.dumps(voci, ensure_ascii=False), encoding="utf-8")
        print("Copia di sicurezza:", copia)
    # una scrittura per operatore e momento originale, per conservare chi e quando
    for v in voci:
        A.salva([v], v.get("operatore"), "copia da Cloudflare")
    with A.closing(A._apri(A.DB)) as c, c:
        c.executemany("UPDATE voci SET quando = ? WHERE tipo = ? AND chiave = ?", [(v["quando"], v["tipo"], v["chiave"]) for v in voci if v.get("quando")])
    locali = {(v["tipo"], v["chiave"]): v["dati"] for v in A.leggi()}
    diverse = [(v["tipo"], v["chiave"]) for v in voci if locali.get((v["tipo"], v["chiave"])) != v["dati"]]
    print("Voci da Cloudflare:", len(voci), dict(Counter(v["tipo"] for v in voci)))
    print("Voci in locale:", len(locali), "| diverse o mancanti:", len(diverse))
    sys.exit(1 if diverse else 0)


if __name__ == "__main__":
    main()
