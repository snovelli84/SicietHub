"""Volume d'affari per anno: dal file Excel di Simone (config) e dalle modifiche fatte nella pagina (data/volume_affari.json, con registro).
In futuro: calcolo automatico dalla dichiarazione IVA."""
import json
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
EXCEL = RADICE / "config/volume_affari_excel.json"
FILE = RADICE / "data/volume_affari.json"
REGISTRO = RADICE / "data/registro.jsonl"
_b = threading.Lock()


def _leggi(p, difetto):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return difetto


def tutti():
    """-> {anno: {valore, fonte, chi?, quando?}}"""
    x = _leggi(EXCEL, {})
    out = {int(a): dict(valore=float(v), fonte=x.get("fonte", "Excel")) for a, v in x.get("valori", {}).items()}
    for a, v in _leggi(FILE, {}).items():
        out[int(a)] = v
    return out


def imposta(anno, valore, nota, chi):
    anno = int(anno)
    if not 2000 <= anno <= 2100:
        raise ValueError("anno non valido")
    valore = float(valore)
    if not 0 <= valore <= 10 ** 10:
        raise ValueError("importo non valido")
    nota = " ".join(str(nota or "").split())[:200]
    with _b:
        FILE.parent.mkdir(exist_ok=True)
        d = _leggi(FILE, {})
        prima = tutti().get(anno, {}).get("valore")
        d[str(anno)] = dict(valore=round(valore, 2), fonte="inserito a mano" + (f": {nota}" if nota else ""), chi=chi, quando=datetime.now().isoformat(timespec="seconds"))
        fd, tmp = tempfile.mkstemp(dir=FILE.parent, prefix=".vol-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, FILE)
        with open(REGISTRO, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(quando=datetime.now().isoformat(timespec="seconds"), chi=chi, azione="volume d'affari", anno=anno, prima=prima, dopo=round(valore, 2), nota=nota), ensure_ascii=False) + "\n")
