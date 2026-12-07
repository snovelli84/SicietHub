"""Capire quali timbrature mancano guardando gli orari, non solo quante sono.

Orario aziendale: 8:00-12:00 e 13:30-17:30, quindi quattro timbrature (entrata, uscita per la pausa, rientro,
uscita). Le timbrature presenti si assegnano, in ordine, alle posizioni con l'orario più vicino."""
from itertools import combinations

NOMI = ("l'entrata del mattino", "l'uscita per la pausa", "il rientro dalla pausa", "l'uscita della sera")
ORARIO = (8 * 60, 12 * 60, 13 * 60 + 30, 17 * 60 + 30)
DOPPIA = 3            # minuti: due timbrature così vicine sono la stessa ripetuta
VICINO = 90           # minuti: entro questo scarto un orario si riconosce senza dubbi


def minuti(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def _elenco(posizioni):
    v = [NOMI[i] for i in posizioni]
    return v[0] if len(v) == 1 else ", ".join(v[:-1]) + " e " + v[-1]


def analizza(timbrature, orari=ORARIO, continuo=False):
    """-> (manca qualcosa?, spiegazione). continuo (Massa): orario senza timbrare la pausa, bastano entrata e uscita."""
    t, doppie = [], []
    for s in timbrature:
        m = minuti(s)
        if t and 0 <= m - t[-1] <= DOPPIA:
            doppie.append(s)
        else:
            t.append(m)
    extra = f"timbratura ripetuta alle {', '.join(doppie)}" if doppie else ""
    n = len(t)
    if continuo and n:
        testo = "" if n % 2 == 0 else "c'è una sola timbratura" if n == 1 else "numero dispari di timbrature: da controllare"
        return bool(testo), "; ".join(x for x in (testo, f"timbratura ripetuta alle {', '.join(doppie)}" if doppie else "") if x)
    unisci = lambda testo: "; ".join(x for x in (testo, extra) if x)
    if n == 0:
        return False, extra
    if n > 4:
        return (True, unisci("numero dispari di timbrature: da controllare")) if n % 2 else (False, extra)
    if n == 4:
        return False, extra
    # le posizioni (in ordine) più vicine agli orari presenti
    scelta = min(combinations(range(4), n), key=lambda c: sum((x - orari[i]) ** 2 for x, i in zip(t, c)))
    sicuro = all(abs(x - orari[i]) <= VICINO for x, i in zip(t, scelta))
    mancano = [i for i in range(4) if i not in scelta]
    if n == 2:
        if not sicuro or scelta in ((0, 1), (2, 3)):         # mezza giornata, oppure orario particolare
            return False, extra
        if scelta == (0, 3):                                 # solo entrata e uscita
            return True, unisci("pausa non timbrata")
        return True, unisci(f"manca {_elenco(mancano)}")
    if n == 1:
        testo = f"c'è solo {NOMI[scelta[0]]}" if sicuro else "una sola timbratura"
        return True, unisci(testo)
    if not sicuro:
        return True, unisci("manca una timbratura (orari insoliti: da controllare)")
    return True, unisci(f"manca {_elenco(mancano)}")


def ore(timbrature, orari=ORARIO, continuo=False):
    """-> (minuti certi, minuti presunti o None). Certi: solo i tratti con entrata e uscita vere.
    Presunti: le timbrature mancanti prese dall'orario aziendale (indicazione, non un dato)."""
    t = []
    for s in timbrature:
        if not (t and 0 <= minuti(s) - t[-1] <= DOPPIA):
            t.append(minuti(s))
    n = len(t)
    if continuo:
        return sum(b - a for a, b in zip(t[::2], t[1::2])), None
    if n == 0 or (n > 4 and n % 2):
        return 0, None
    if n >= 4:
        return sum(b - a for a, b in zip(t[::2], t[1::2])), None
    scelta = min(combinations(range(4), n), key=lambda c: sum((x - orari[i]) ** 2 for x, i in zip(t, c)))
    if not all(abs(x - orari[i]) <= VICINO for x, i in zip(t, scelta)):
        return (t[1] - t[0], None) if n == 2 else (0, None)
    p = dict(zip(scelta, t))
    certi = sum(p[u] - p[e] for e, u in ((0, 1), (2, 3)) if e in p and u in p)
    if scelta in ((0, 1), (2, 3)):                       # mezza giornata completa
        return certi, None
    if n == 1:
        return 0, None
    tutte = [p.get(i, orari[i]) for i in range(4)]
    return certi, tutte[1] - tutte[0] + tutte[3] - tutte[2]


def ipotesi(timbrature, orari=ORARIO, continuo=False):
    """In parole: che cosa si è supposto per le ore presunte."""
    if ore(timbrature, orari, continuo)[1] is None:
        return ""
    t = []
    for s in timbrature:
        if not (t and 0 <= minuti(s) - t[-1] <= DOPPIA):
            t.append(minuti(s))
    scelta = min(combinations(range(4), len(t)), key=lambda c: sum((x - orari[i]) ** 2 for x, i in zip(t, c)))
    hm = lambda m: f"{m // 60}:{m % 60:02d}"
    mancano = [i for i in range(4) if i not in scelta]
    parti = []
    if 1 in mancano and 2 in mancano:
        parti.append(f"pausa {hm(orari[1])}–{hm(orari[2])}")
        mancano = [i for i in mancano if i not in (1, 2)]
    nomi = ("entrata alle", "uscita per la pausa alle", "rientro alle", "uscita alle")
    parti += [f"{nomi[i]} {hm(orari[i])}" for i in mancano]
    return "se " + " e ".join(parti)
