"""Sicurezza sul lavoro per persona, da Quartaevo (sola lettura): data dell'ultima visita medica generale e abilitazioni/corsi con scadenza.
Della sorveglianza sanitaria si legge SOLO la data della visita (DT_HEALTH_GENERAL): niente giudizio, osservazioni, alcol/droga, file.
Le sigle sono quelle usate nei POS (Allegato 2)."""
import re
import time
from datetime import date, timedelta

import documenti as DOC
import incrocio as I

# competenza di Quartaevo -> sigla del POS (o descrizione breve se non ne ha una)
SIGLE = {
    "QUALIFICA PREPOSTO": "PR", "NOMINA PES": "PES", "NOMINA PAV": "PAV", "NOMINA PEI": "PEI",
    "ABILITAZIONE PER LAVORI IN QUOTA E DPI 3 CAT": "DPI3(ia)", "ABILITAZIONE USO DPI VIE RESPIRATORE - APVR": "DPI3(vr)",
    "ABILITAZIONE LAVORI SPAZI CONFINATI": "AC", "ABILITAZIONE PLE": "PLE", "ABILITAZIONE USO GRU SU AUTOCARRO": "GRU",
    "ABILITAZIONE ADDETTO TRAFFICO VEICOLARE": "TV", "ABILITAZIONE CARRELLI ELEVATORI": "CE",
    "QUALIFICA ADDETTO ANTINCENDIO": "Antincendio", "QUALIFICA PRIMO SOCCORSO": "Primo soccorso", "QUALIFICA RLS": "RLS",
}
# altre competenze di sicurezza da mostrare, senza sigla del POS
ALTRE = ("FORMAZIONE LAVORATORI ART. 37", "ABILITAZIONE LAVORI ELETTRICI", "ABILITAZIONE USO DPI ELETTRICI", "ABILITAZIONE DIISOCIANATI",
         "ATEX", "ABILITAZIONE GRU MOBILI CON BRACCIO TELESCOPICO", "ABILITAZIONE CARRELLI TELESCOPICI", "ABILITAZIONE PREPOSTO TRAFFICO VEICOLARE",
         "ABILITAZIONE CARROPONTE", "QUALIFICA ASPP", "QUALIFICA RSPP", "CEI-cabine BT-MT")
PERIODICITA = {"Annuale": 12, "Biennale": 24, "Triennale": 36, "Quinquennale": 60}
PREAVVISO = 60                    # giorni: «in scadenza»
_cache = [0.0, None]


def _data(x):
    return x.date() if x and x.year > 1900 else None


def _norma(s):
    return " ".join(sorted(I.parole(s)))


def _leggi():
    """-> {nome normalizzato: dict(cognome, nome, visita, competenze=[(descrizione, fatto, scade)])}. Si rilegge ogni 10 minuti."""
    if _cache[1] is not None and time.time() - _cache[0] < 600:
        return _cache[1]
    c = DOC._conn()
    try:
        cur = c.cursor()
        per = {}
        for cod, cogn, nome, visita in cur.execute(
                "SELECT e.COD_RIFERIMENTO, RTRIM(e.TXT_SURNAME), RTRIM(e.TXT_NAME), h.DT_HEALTH_GENERAL FROM dbo.MYQBT_HRDSSR h "
                "JOIN dbo.MYQBT_EMPLYE e ON e.COD_RIFERIMENTO = h.KEY_EMPLOYEE WHERE h.COD_RIFERIMENTO IS NOT NULL AND e.TEST_ = '0'").fetchall():
            per[cod] = dict(cognome=cogn or "", nome=nome or "", visita=_data(visita), competenze=[])
        for cod, desc, fatto, scade in cur.execute(
                "SELECT h.KEY_EMPLOYEE, RTRIM(k.DES_INSTANCE), s.DT_SKILL, s.DT_SKILL_DUE FROM dbo.MYQBT_HRDSSRDET_SKILL s "
                "JOIN dbo.MYQBT_HRDSSR h ON h.COD_AZIENDA = s.COD_AZIENDA AND h.COD_CICLO = s.COD_CICLO AND h.REV_CICLO = s.REV_CICLO AND h.COD_RIFERIMENTO = s.COD_RIFERIMENTO "
                "JOIN dbo.MYQBT_HRSKIL k ON k.COD_RIFERIMENTO = s.KEY_SKILL WHERE h.COD_RIFERIMENTO IS NOT NULL").fetchall():
            if cod in per and desc:
                per[cod]["competenze"].append((desc.strip(), _data(fatto), _data(scade)))
    finally:
        c.close()
    _cache[0], _cache[1] = time.time(), {_norma(f'{p["cognome"]} {p["nome"]}'): p for p in per.values()}
    return _cache[1]


def stato(scadenza, oggi=None):
    """'scaduto' | 'in scadenza' (entro 60 giorni) | 'valido' | '' se manca la scadenza."""
    oggi = oggi or date.today()
    if not scadenza:
        return ""
    return "scaduto" if scadenza < oggi else "in scadenza" if scadenza <= oggi + timedelta(days=PREAVVISO) else "valido"


def aggiungi_mesi(d, mesi):
    m = d.month - 1 + mesi
    y, m = d.year + m // 12, m % 12 + 1
    ultimo = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, ultimo))


def sigle_pos(competenze, oggi=None):
    """Le sigle del POS (solo abilitazioni NON scadute), nell'ordine usato nei POS. DPI3: (ia), (vr) o (vr+ia)."""
    oggi = oggi or date.today()
    valide = {SIGLE[d] for d, f, s in competenze if d in SIGLE and (s is None or s >= oggi)}
    out = []
    dpi = [x for x in ("vr", "ia") if f"DPI3({x})" in valide]
    if dpi:
        out.append("DPI3(" + "+".join(dpi) + ")")
    for sg in ("PES", "PAV", "PEI", "PLE", "PR", "TV", "AC", "GRU", "CE"):
        if sg in valide:
            out.append(sg)
    return out


def persona(nome, periodicita="", oggi=None):
    """Dati di sicurezza della persona, abbinata per nome; None se non c'è in Quartaevo."""
    oggi = oggi or date.today()
    dati = _leggi()
    trovati = I.abbina(dict(cognome=nome, nome=""), {k: k for k in dati})
    if len(trovati) != 1:
        return None
    p = dati[trovati[0]]
    prossima = aggiungi_mesi(p["visita"], PERIODICITA[periodicita]) if p["visita"] and periodicita in PERIODICITA else None
    rilevanti = [(d, f, s) for d, f, s in p["competenze"] if d in SIGLE or d in ALTRE]
    abil = sorted(({"competenza": d, "sigla": SIGLE.get(d, ""), "fatto": f.isoformat() if f else "", "scade": s.isoformat() if s else "", "stato": stato(s, oggi)}
                   for d, f, s in rilevanti), key=lambda x: (x["sigla"] == "", x["sigla"] or x["competenza"], x["fatto"]))
    return dict(visita=dict(ultima=p["visita"].isoformat() if p["visita"] else "", periodicita=periodicita,
                            prossima=prossima.isoformat() if prossima else "", stato=stato(prossima, oggi) if prossima else ""),
                abilitazioni=abil, sigle_pos=sigle_pos(p["competenze"], oggi))
