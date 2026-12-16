"""Cerca i Word dei POS nelle cartelle delle commesse sul file server (SOLA LETTURA): per ogni commessa guarda le cartelle di sicurezza
(06_Sicur, sicurezza, ...) e registra i .doc/.docx con «POS» nel nome, con data e dimensione. Salva in analisi/elenco_pos.json."""
import json, os, sys, time
from datetime import datetime
BASE = "/Users/siciet_ai/mnt-fs/Siciet/SICIET Commesse"
USCITA = "/Users/siciet_ai/SicietHub/pos-sicurezza/analisi/elenco_pos.json"
DA = datetime(2025, 1, 1).timestamp()

def cartelle_sicurezza(d):
    try:
        return [os.path.join(d, n) for n in os.listdir(d) if n.lower().startswith(("06_sic", "sicur"))]
    except OSError:
        return []

def cerca(radice, profondita=0, out=None):
    out = [] if out is None else out
    if profondita > 5:
        return out
    try:
        with os.scandir(radice) as it:
            for e in it:
                if e.name.startswith("~$"):
                    continue
                try:
                    if e.is_dir(follow_symlinks=False):
                        cerca(e.path, profondita + 1, out)
                    elif e.name.lower().endswith((".docx", ".doc")) and "pos" in e.name.lower():
                        st = e.stat()
                        out.append(dict(file=e.path[len(BASE) + 1:], mtime=datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d"), kb=st.st_size // 1024))
                except OSError:
                    pass
    except OSError:
        pass
    return out

res = {}
nomi = sorted(os.listdir(BASE))
for i, n in enumerate(nomi):
    p = os.path.join(BASE, n)
    if not os.path.isdir(p):
        continue
    trovati = []
    for s in cartelle_sicurezza(p):
        trovati += cerca(s)
    if trovati:
        res[n] = trovati
    if i % 25 == 0:
        json.dump(dict(avanzamento=f"{i}/{len(nomi)}", commesse=res), open(USCITA, "w"), ensure_ascii=False, indent=1)
json.dump(dict(avanzamento="finito", commesse=res), open(USCITA, "w"), ensure_ascii=False, indent=1)
print("finito", len(res), "commesse con POS Word")
