"""Stato ferie e permessi: prospetto del consulente paghe «Situazione ratei di ferie e permessi - Quantita»
(Paghe Infinity, PDF con tutti i dipendenti). Valori in ore. Lettura testuale, con controlli aritmetici."""
import json
import re
from datetime import datetime
from itertools import product

import archivio as A
import cartellini as C

MESI = {"gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6, "luglio": 7, "agosto": 8,
        "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12}
PERSONA = re.compile(r"^(\d{7}) (.+?) (Ass\.|Cess\.|Dim\.)\s*(\d\d/\d\d/\d{4})?\s*$")
VOCE = re.compile(r"^(F0\d) (.+?) H ([-\d.,]+) (\d+)((?: -?[\d.]+,\d+)*)\s*$")
NOMI = {"F01": "ferie", "F02": "exfest", "F03": "par", "F04": "flessibilita"}


def _n(s):
    return float(s.replace(".", "").replace(",", "."))


def _saldi(v):
    """Possibili saldi per un gruppo di colonne (residuo|maturato, goduto, saldo) con quelle vuote omesse."""
    n = len(v)
    if n == 0:
        return [0.0]
    if n == 1:
        return [v[0], 0.0]
    if n == 2:
        return [v[1], v[0] - v[1]]                       # (valore, saldo) oppure (valore, goduto)
    if n == 3 and abs(v[0] - v[1] - v[2]) < 0.02:
        return [v[2]]
    return []


def _spezza(p, residuo):
    """Divide i valori prima del residuo totale in (saldo anno precedente, saldo anno in corso):
    residuo totale = saldo precedente + saldo in corso (identità del prospetto)."""
    for fp in range(3, -1, -1):
        if fp > len(p) or len(p) - fp > 3:
            continue
        for sp, sc in product(_saldi(p[:fp]), _saldi(p[fp:])):
            if abs(sp + sc - residuo) < 0.02:
                return round(sp, 2), round(sc, 2)
    return None, None


def leggi(testo):
    m = re.search(r"Periodo di elaborazione:\s*\n?\s*(\w+) (\d{4})", testo)
    if not m or m[1].lower() not in MESI:
        raise ValueError("Non riconosco il periodo: serve il prospetto «Situazione ratei di ferie e permessi».")
    periodo = f"{m[2]}-{MESI[m[1].lower()]:02d}"
    persone, corrente = {}, None
    for riga in testo.splitlines():
        riga = riga.strip()
        p = PERSONA.match(riga)
        if p:
            corrente = persone.setdefault(p[2].strip(), {"matricola": p[1], "stato": p[3], "data": p[4] or "", "voci": {}})
            continue
        v = VOCE.match(riga)
        if v and corrente is not None:
            cod, annuo = v[1], _n(v[3])
            num = [_n(x) for x in v[5].split()]
            mensile = annuo / 12
            if num and abs(num[0] - mensile) < 0.00002 and (len(num) <= 2 or abs(num[1] - mensile) < 0.00002):
                residuo, sp, sc = 0.0, 0.0, 0.0              # nessun residuo: la prima cifra è già il rateo mensile
            else:
                trovato = False
                for idx in (i for i, x in enumerate(num) if i >= 1 and abs(x - mensile) < 0.00002):
                    residuo = num[idx - 1]
                    sp, sc = _spezza(num[:idx - 1], residuo)
                    if sp is not None:
                        trovato = True
                        break
                if not trovato:
                    continue
            corrente["voci"][NOMI.get(cod, cod)] = dict(descrizione=v[2].strip(), annuo=annuo, mensile=round(mensile, 2),
                                                        residuo=round(residuo, 2), prec=sp, corrente=sc)
    if not persone:
        raise ValueError("Nessun dipendente trovato nel prospetto.")
    return {"periodo": periodo, "persone": persone}


def da_pdf(contenuto):
    return leggi(C.testo_pdf(contenuto))


def salva(d, chi, da):
    cart = A.DATI / "ferie"
    cart.mkdir(exist_ok=True)
    d = dict(d, caricato=datetime.now().isoformat(timespec="seconds"), da=chi or da)
    (cart / f"{d['periodo']}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def periodi():
    cart = A.DATI / "ferie"
    return sorted((p.stem for p in cart.glob("*.json")), reverse=True) if cart.exists() else []


def carica(periodo=""):
    ps = periodi()
    periodo = periodo if periodo in ps else (ps[0] if ps else "")
    if not periodo:
        return {"periodi": [], "periodo": "", "persone": {}}
    d = json.loads((A.DATI / "ferie" / f"{periodo}.json").read_text(encoding="utf-8"))
    d["periodi"] = ps
    return d
