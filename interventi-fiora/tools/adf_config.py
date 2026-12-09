"""Collega il Mac mini al servizio dei rapporti dal campo.  python tools/adf_config.py
Chiede l'indirizzo del worker e la chiave (la stessa messa come CHIAVE_MAC su Cloudflare): la chiave va nel Portachiavi, non in un file."""
import getpass
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import archivio  # noqa: E402

url = input("Indirizzo del worker (https://siciet-adf.….workers.dev): ").strip().rstrip("/")
if not url.startswith("https://"):
    sys.exit("L'indirizzo deve iniziare con https://")
chiave = getpass.getpass("Chiave del Mac mini (CHIAVE_MAC): ").strip()
if len(chiave) < 24:
    sys.exit("Chiave troppo corta: usa almeno 24 caratteri a caso.")
archivio.DATI.mkdir(mode=0o700, exist_ok=True, parents=True)
(archivio.DATI / "adf.json").write_text(json.dumps({"url": url}))
subprocess.run(["/usr/bin/security", "add-generic-password", "-U", "-s", "siciet-adf-chiave", "-a", "interventi", "-w", chiave], check=True)
print("Fatto. Il Mac mini si collega da solo entro un paio di minuti (o da Impostazioni: «Sincronizza ora»).")
