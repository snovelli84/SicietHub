"""Legge il «Riepilogo» del materiale (.xls) e carica l'elenco atteso. Rifare l'import non cancella arrivi e controlli.
Uso:  python importa.py Riepilogo.xls S2040 1"""
import re
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent / "hr-locale" / "lib"))     # xlrd

import deposito as D

# inglese del fornitore -> (inglese per la packing list, italiano)
TIPI = {
    "Rect. straight duct": ("Rectangular straight duct", "Canale rettangolare diritto"),
    "Rect. end cap": ("Rectangular end cap", "Fondello di chiusura rettangolare"),
    "Rect. offset": ("Rectangular offset", "Disassamento rettangolare"),
    "Radius elbow": ("Radius elbow", "Curva a raggio"),
    "Square elbow": ("Square elbow", "Curva a spigolo"),
    "Square-to-round transition": ("Square-to-round transition", "Raccordo quadro-tondo"),
    "Extraction Grill": ("Extraction grille", "Griglia di estrazione"),
    "Supply Grill": ("Supply grille", "Bocchetta di mandata"),
    "Damper": ("Volume control damper", "Serranda di taratura"),
    "Frame Wire": ("Wire mesh frame", "Telaio con rete"),
    "Glass wool blanket": ("Glass wool blanket", "Materassino in lana di vetro"),
    "Chicken Wire": ("Chicken wire", "Rete esagonale"),
    "Self Adhesive Hanger": ("Self-adhesive insulation pin", "Chiodo adesivo per isolante"),
    "Locking Washer": ("Locking washer", "Rondella di bloccaggio"),
    "Caps": ("Pin caps", "Cappucci per chiodi"),
    "Aluminium Foil Tape 75 mm": ("Aluminium foil tape 75 mm", "Nastro in alluminio 75 mm"),
    "Transparent silicone": ("Transparent silicone", "Silicone trasparente"),
    "Screw": ("Screw", "Vite"),
    "threaded rod": ("Threaded rod", "Barra filettata"), "nut": ("Nut", "Dado"),
    "washer": ("Washer", "Rondella"), "tube": ("Tube", "Tubo"),
}
CIRCUITI = {"FR": "Fresh air", "EX": "Exhaust air", "SU": "Supply air", "RE": "Return air"}


def materiale(m):
    k = re.sub(r"\s+", "", str(m)).upper()
    if k.startswith("GS"):
        return "Galvanized steel Z275", "Acciaio zincato Z275"
    if k in ("SS316", "SS304"):
        return f"Stainless steel AISI {k[2:]}", f"Acciaio inox AISI {k[2:]}"
    if k in ("INOX", "A4"):
        return "Stainless steel", "Acciaio inox"
    if k.startswith("ALUMIN"):
        return "Aluminium", "Alluminio"
    return str(m).strip(), str(m).strip()


def num(v):
    return str(int(v)) if isinstance(v, float) and v == int(v) else str(v).strip()


def misure(a, b="", lung=""):
    s = " × ".join(x for x in (num(a), num(b)) if x)
    return s + (f" × L {num(lung)}" if num(lung) else "")


def voce(categoria, codice, tipo, **altro):
    en, it = TIPI.get(tipo.strip(), (tipo.strip(), tipo.strip()))
    m = materiale(altro.pop("materiale", ""))
    return dict(dict(categoria=categoria, codice=codice, desc_en=en, desc_it=it, mat_en=m[0], mat_it=m[1], misure="",
                     circuito="", giunti="", note="", qta=1, um="pz", pezzo=1, viaggio=""), **altro)


def leggi(percorso):
    import xlrd
    b = xlrd.open_workbook(percorso)
    foglio = lambda n: [b.sheet_by_name(n).row_values(i) for i in range(b.sheet_by_name(n).nrows)]
    out = []
    for nome in ("Fresh Air Duct", "Exaust Air", "Supply Air", "Return Air"):
        for r in foglio(nome)[1:]:
            tag = str(r[1]).strip()
            if tag:
                out.append(voce("Canali", tag, r[3], materiale=r[4], misure=misure(r[5], r[6], r[7]),
                                circuito=CIRCUITI.get(tag.split("-")[1], ""), giunti=f"{r[8]} / {r[9]}".strip(" /"),
                                note=" · ".join(x for x in (str(r[10]).strip(), "Morsetti: " + ", ".join(
                                    f"{num(r[c])} {t}" for c, t in ((11, "piccoli"), (12, "grandi"), (13, "inox")) if num(r[c]))
                                    if any(num(r[c]) for c in (11, 12, 13)) else "") if x), viaggio=str(r[14]).strip() if len(r) > 14 else ""))
    for r in foglio("Flexible Connection"):
        if str(r[1]).startswith("FC"):
            v = voce("Giunti flessibili", r[1].strip(), "Flexible connection", materiale=r[4], misure=misure(r[5], r[6]),
                     circuito=str(r[2]).strip().capitalize(), giunti=f"{r[7]} / {r[8]}")
            v.update(desc_it="Giunto flessibile", note=str(r[3]).strip())
            out.append(v)
    for r in foglio("Diff_Damper_Net")[2:]:
        if str(r[1]).strip():
            out.append(voce("Griglie e serrande", str(r[1]).strip(), r[2], materiale=r[5], misure=misure(r[3], r[4]),
                            note=f"Pallet {num(r[6])}" if num(r[6]) else ""))
    for r in foglio("Access Door")[2:]:
        if isinstance(r[0], float):
            v = voce("Portine di ispezione", f"AD-{int(r[0]):02d}", "Access door", materiale=r[3],
                     misure=misure(r[4], r[5]), note=f"su {r[2]}")
            v.update(desc_en=f"Access door ({r[1]})", desc_it=f"Portina di ispezione ({r[1]})")
            out.append(v)
    sfuso = lambda *a, **k: out.append(voce(*a, pezzo=0, **k))
    sezione = ""
    for r in foglio("Insulation"):
        a = str(r[0]).strip()
        if a in ("Wool and Wire", "Hanger", "Accessories"):
            sezione = a
        elif a.startswith("Alluminium"):
            sezione = "alu"
        elif not a:
            continue
        elif sezione == "alu":
            v = voce("Lamierini alluminio", f"AL {a}", "Aluminium cladding", qta=r[1], pezzo=0, note=f"Pallet {r[2]}")
            v.update(desc_en=f"Aluminium cladding for {a}", desc_it=f"Lamierino di alluminio per {a}",
                     mat_en="Aluminium", mat_it="Alluminio")
            out.append(v)
        else:
            col = 1 if sezione != "Accessories" else None
            dim = f"sp. {num(r[1])} mm" if sezione == "Wool and Wire" and num(r[1]) else f"L {num(r[1])}" if num(r[1]) else ""
            um = {"Wool and Wire": "rotoli"}.get(sezione, "pz")
            qta = r[3] if sezione == "Wool and Wire" else r[4]
            conf = (f"{num(r[2])} mq a rotolo, {num(r[4])} mq in tutto" if sezione == "Wool and Wire"
                    else f"{num(r[3])} scatole da {num(r[2])}" if num(r[3]) else "")
            sfuso("Isolamento", f"IS {a}" + (f" {num(r[1])}" if col and num(r[1]) else ""), a, misure=dim, qta=qta, um=um,
                  note=" · ".join(x for x in (f"Pallet {num(r[5])}", conf) if x))
    for r in foglio("Accessories")[1:]:
        if isinstance(r[0], float):
            v = voce("Accessori", f"AC-{int(r[0]):02d}", str(r[2]).strip(), qta=r[4], um=str(r[3]).strip(), pezzo=0)
            v.update(desc_it=str(r[1]).strip())
            out.append(v)
    for r in foglio("Tie Road")[1:]:
        if isinstance(r[0], float):
            m = re.match(r"\s*(\d+(?:\.\d+)?)\s*(\w*)", str(r[5]))
            sfuso("Barre e tiranti", f"TR-{int(r[0]):02d}", str(r[1]).strip(), materiale=r[2],
                  misure=f"Ø {num(r[3])}" + (f" × L {num(r[4])}" if num(r[4]) else ""),
                  qta=float(m[1]), um="m" if m[2] == "mtl" else "pz")
    for v in out:  # regola di Simone (04/12/2026): numero di pallet (in giallo nel riepilogo) = 1° viaggio
        if any(p.startswith("Pallet ") for p in v["note"].split(" · ")):
            v["viaggio"] = "1° viaggio"
    return out


if __name__ == "__main__":
    percorso, commessa, ondata = sys.argv[1], sys.argv[2], int(sys.argv[3])
    righe = leggi(percorso)
    D.carica_voci(commessa, ondata, righe)
    from collections import Counter
    for k, n in Counter(r["categoria"] for r in righe).items():
        print(f"{k:24} {n}")
    print("totale righe", len(righe))
