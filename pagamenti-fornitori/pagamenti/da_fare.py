"""Voci «Da fare» per l'Area riservata dell'HUB: cosa deve fare adesso una persona in SICIET Pagamenti.
Il conteggio è quello della schermata di apertura di Pagamenti: fatture non ancora confermate (da valutare o in parte) che scadono da oggi
fino a fine mese o a 15 giorni da oggi, la data più lontana; senza scadenze sospette e sotto soglia. Il capo commessa conta le sue,
Amministrazione e Direzione tutte. Per l'Amministrazione c'è anche il conteggio dei pagamenti non autorizzati da bloccare in Mago."""
import calendar
from datetime import date, timedelta

GIORNI = 15


def limite(oggi):
    """Come limiteFinestra() della pagina: il più lontano tra fine mese e oggi + 15 giorni."""
    fine_mese = date(oggi.year, oggi.month, calendar.monthrange(oggi.year, oggi.month)[1])
    return max(fine_mese, oggi + timedelta(days=GIORNI))


def _data(iso):
    a, m, g = iso.split("-")
    return f"{g}/{m}"


def _scadenza(f):
    try:
        return date.fromisoformat(f["scadenza"])
    except (KeyError, TypeError, ValueError):
        return None


def voci(fatture, soglia, stati, oggi=None, mie=None, amministrazione=False):
    """fatture: ultima estrazione; stati: {fattura_id: stato}; mie: nomi dei responsabili (None = tutte le fatture)."""
    oggi = oggi or date.today()
    lim = limite(oggi)
    da_confermare = []
    for f in fatture:
        s = _scadenza(f)
        if (abs(f["da_pagare"]) < soglia or f.get("scadenza_sospetta") or s is None or not oggi <= s <= lim
                or stati.get(f["id"]) not in ("da_valutare", "parziale")):
            continue
        if mie is not None and not any(q["responsabile"] in mie for q in f["commesse"]):
            continue
        da_confermare.append((s, f))
    out = []
    if da_confermare:
        n = len(da_confermare)
        prima = min(da_confermare, key=lambda x: x[0])
        giorni = (prima[0] - oggi).days
        out.append(dict(id="da_confermare", urgenza="alta" if giorni <= 7 else "media", scadenza=prima[0].isoformat(),
                        titolo=f"{n} fattur{'a' if n == 1 else 'e'} fornitor{'e' if n == 1 else 'i'} da confermare",
                        dettaglio=f"In scadenza entro il {lim.strftime('%d/%m')} · la prima {'oggi' if giorni == 0 else 'il ' + _data(prima[0].isoformat())} ({prima[1]['fornitore']}) · SICIET Pagamenti"))
    if amministrazione:
        da_bloccare = [f for f in fatture if stati.get(f["id"]) == "da_bloccare" and abs(f["da_pagare"]) >= soglia]
        if da_bloccare:
            n = len(da_bloccare)
            out.append(dict(id="da_bloccare", urgenza="alta", titolo=f"{n} pagament{'o' if n == 1 else 'i'} non autorizzat{'o' if n == 1 else 'i'} da bloccare in Mago",
                            dettaglio="Il capo commessa ha deciso di non pagare · SICIET Pagamenti"))
    return out
