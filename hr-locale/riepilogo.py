"""Lettura del «RIEPILOGO_ORE_AAAA_MM.xls»: un foglio per giorno (nome, ore totali, ore per commessa, note).
Al posto delle ore: F ferie, P permesso, M malattia; «6/P» = 6 ore lavorate più permesso."""
import calendar
import re
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent / "lib"))

SIGLE = {"F": "Ferie", "P": "Permesso", "M": "Malattia"}


def valore(v, nota=""):
    """-> (ore, sigla)"""
    if isinstance(v, (int, float)):
        return float(v), nota.strip().upper()
    s = str(v).strip()
    m = re.fullmatch(r"([\d]+(?:[.,]\d+)?)\s*/\s*(\w+)", s)
    if m:
        return float(m[1].replace(",", ".")), m[2].upper()
    if re.fullmatch(r"[\d]+(?:[.,]\d+)?", s):
        return float(s.replace(",", ".")), nota.strip().upper()
    return 0.0, (s or nota.strip()).upper()


def testo(v):
    return str(int(v)) if isinstance(v, float) and v == int(v) else str(v).strip()


def leggi(contenuto):
    """-> dict(mese 'AAAA-MM', persone={nome: dict(gruppo, giorni={data: dict(ore, sigla, commesse)})})"""
    import xlrd
    try:
        b = xlrd.open_workbook(file_contents=contenuto)
        d = xlrd.xldate_as_datetime(b.sheet_by_name("Riepilogo").cell_value(0, 0), b.datemode)
    except Exception as e:                                      # noqa: BLE001
        raise ValueError("Non sembra un «RIEPILOGO ORE» in formato .xls.") from e
    persone = {}
    for giorno in range(1, calendar.monthrange(d.year, d.month)[1] + 1):
        if f"{giorno:02d}" not in b.sheet_names():
            continue
        s = b.sheet_by_name(f"{giorno:02d}")
        if s.nrows < 4 or s.ncols < 4:
            continue
        col_note = next((c for c in range(s.ncols) if str(s.cell_value(0, c)).strip() == "NOTE"), None)
        fine, gruppo = col_note or s.ncols, ""
        for i in range(3, s.nrows):
            nome = " ".join(str(s.cell_value(i, 1)).split())
            if not nome:
                gruppo = str(s.cell_value(i, 0)).strip() or gruppo
                continue
            if not gruppo:
                continue
            ore, sigla = valore(s.cell_value(i, 2), str(s.cell_value(i, col_note)) if col_note else "")
            commesse = [[testo(s.cell_value(2, c)), s.cell_value(i, c)] for c in range(3, fine)
                        if isinstance(s.cell_value(i, c), float) and s.cell_value(i, c)]
            p = persone.setdefault(nome, dict(gruppo=gruppo, giorni={}))
            p["giorni"][f"{d.year}-{d.month:02d}-{giorno:02d}"] = dict(ore=ore, sigla=sigla, commesse=commesse)
    if not persone:
        raise ValueError("Nel file non trovo i fogli dei giorni.")
    return dict(mese=f"{d.year}-{d.month:02d}", persone=persone)
