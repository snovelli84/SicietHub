"""Scheda paghe: per persona e mese, ore da timbrature (Sfera) e da rapportini (Mago), più giustificativi
e definitivo scritti da HR. Regola di calcolo approvata «per ora» il 04/12/2026: è in valutazione."""
import calendar
from datetime import date, datetime

import archivio as A
import incrocio as I
import timbrature as T

PASSO = 30            # ogni timbratura si arrotonda alla mezz'ora...
TOLLERANZA = 5        # ...con 5 minuti di tolleranza
PAUSA_MASSA = 60      # a Massa la pausa non si timbra: si toglie con due sole timbrature...
OLTRE = 6 * 60        # ...e più di 6 ore
GIORNATA = 8          # dal lunedì al venerdì oltre queste ore è straordinario
VOCI = ("ord", "str", "sab")


def ore_pagabili(timbrature, massa=False, riposo=False):
    """-> ore arrotondate; None se manca una timbratura (la cella resta vuota)."""
    if not timbrature:
        return 0
    t = []
    for s in timbrature:
        if not (t and 0 <= T.minuti(s) - t[-1] <= T.DOPPIA):
            t.append(T.minuti(s))
    if len(t) % 2 or T.analizza(timbrature, continuo=massa or riposo)[0]:
        return None
    entrate = [(x - TOLLERANZA + PASSO - 1) // PASSO * PASSO for x in t[::2]]
    uscite = [(x + TOLLERANZA) // PASSO * PASSO for x in t[1::2]]
    m = sum(max(0, u - e) for e, u in zip(entrate, uscite))
    if massa and len(t) == 2 and m > OLTRE:
        m -= PAUSA_MASSA
    return m / 60


def dividi(ore, sabato, festivo):
    """Domeniche e festivi in Str, il sabato in Sab, gli altri giorni Ord fino a 8 e il resto Str."""
    d = dict(ord=0, str=0, sab=0)
    if festivo:
        d["str"] = ore
    elif sabato:
        d["sab"] = ore
    else:
        d["ord"], d["str"] = min(ore, GIORNATA), max(0, ore - GIORNATA)
    return {k: round(v, 2) for k, v in d.items()}


def giorni(mese, persona, cartellino, stampa_mese, codici, rapportini, oggi=None):
    oggi = oggi or date.today().isoformat()
    anno, m = int(mese[:4]), int(mese[5:])
    festivi = I.festivita(anno)
    stampa = (cartellino or {}).get("stampato_il") or stampa_mese
    out = []
    for n in range(1, calendar.monthrange(anno, m)[1] + 1):
        data = f"{mese}-{n:02d}"
        w = date(anno, m, n).weekday()
        festivo, sabato = w == 6 or data in festivi, w == 5
        g = None
        if cartellino and data < oggi and (not stampa or data < stampa):
            g = cartellino["giorni"].get(data)
        timb = (g or {}).get("timbrature", [])
        ore = ore_pagabili(timb, (g or {}).get("sede") == "Massa", festivo or sabato)
        rapp = round(sum(rapportini.get((c, data), 0) for c in codici), 2) if data < oggi else 0
        out.append(dict(data=data, tipo="festivo" if festivo else "sabato" if sabato else "",
                        timbrature=timb, incompleta=ore is None,
                        tim=dividi(ore or 0, sabato, festivo), rap=dividi(rapp, sabato, festivo),
                        prima_assunzione=data < persona.get("assunto", "")))
    return out


def archiviate(mese):
    return A._leggi(f"paghe/{mese}.json", {})


def _numero(v):
    if v in (None, ""):
        return None
    n = round(float(str(v).replace(",", ".")), 2)
    if not 0 <= n <= 24:
        raise ValueError("Le ore di un giorno vanno da 0 a 24.")
    return n


def pulisci(mese, manuali):
    """Quello che arriva dalla pagina: solo giorni del mese, ore valide, note brevi."""
    out = {}
    for data, v in manuali.items():
        datetime.strptime(data, "%Y-%m-%d")
        if not data.startswith(mese + "-"):
            raise ValueError("Giorno fuori dal mese.")
        r = {}
        for campo in ("giu", "def"):
            ore = {k: _numero(v.get(campo, {}).get(k)) for k in VOCI}
            ore = {k: x for k, x in ore.items() if x is not None}
            if ore:
                r[campo] = ore
        if str(v.get("nota") or "").strip():
            r["nota"] = str(v["nota"]).strip()[:120]
        if r:
            out[data] = r
    return out


def registra(mese, badge, azione, operatore, postazione, manuali=None, istantanea=None):
    """azione: salva | chiudi | riapri. Una scheda chiusa non si modifica: prima va riaperta."""
    with A._blocco:
        tutte = archiviate(mese)
        s = tutte.get(badge, {})
        if azione == "riapri":
            s.pop("chiusa", None)
        elif s.get("chiusa"):
            raise ValueError("La scheda è chiusa: per modificarla va riaperta.")
        else:
            if manuali is not None:
                s["giorni"] = pulisci(mese, manuali)
            if azione == "chiudi":
                if not operatore.strip():
                    raise ValueError("Scrivi il tuo nome prima di chiudere la scheda.")
                s["chiusa"] = dict(quando=datetime.now().isoformat(timespec="seconds"), operatore=operatore,
                                   scheda=istantanea)          # i dati restano quelli del momento della chiusura
        tutte[badge] = s
        A._scrivi(f"paghe/{mese}.json", tutte)
        A._storico(azione=f"paghe-{azione}", mese=mese, badge=badge, operatore=operatore, postazione=postazione)
