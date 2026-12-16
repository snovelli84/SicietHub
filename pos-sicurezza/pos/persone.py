"""Persone, visite mediche e abilitazioni da Quartaevo (SOLA LETTURA, permessi per colonna). Della sorveglianza sanitaria si legge SOLO
la data dell'ultima visita (DT_HEALTH_GENERAL): niente giudizio, osservazioni, alcol/droga, file. Le sigle sono quelle dei POS (Allegato 2)."""
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from .db import CFG
from .nomi import chiave, stessa

COMMESSE = Path(__file__).resolve().parent.parent.parent / "dashboard-commesse"
SERVER, DATABASE, PORTACHIAVI = "192.168.1.156,1433", "Q3", "quartaevo-sql"
QUALIFICA = {"EMPQUL0001": "Operaio", "EMPQUL0002": "Impiegato", "EMPQULA": "Dipendente", "EMPQULI": "Apprendista"}
SIGLE = {
    "QUALIFICA PREPOSTO": "PR", "NOMINA PES": "PES", "NOMINA PAV": "PAV", "NOMINA PEI": "PEI",
    "ABILITAZIONE PER LAVORI IN QUOTA E DPI 3 CAT": "DPI3(ia)", "ABILITAZIONE USO DPI VIE RESPIRATORE - APVR": "DPI3(vr)",
    "ABILITAZIONE LAVORI SPAZI CONFINATI": "AC", "ABILITAZIONE PLE": "PLE", "ABILITAZIONE USO GRU SU AUTOCARRO": "GRU",
    "ABILITAZIONE ADDETTO TRAFFICO VEICOLARE": "TV", "ABILITAZIONE CARRELLI ELEVATORI": "CE",
    "QUALIFICA ADDETTO ANTINCENDIO": "Antincendio", "QUALIFICA PRIMO SOCCORSO": "Primo soccorso", "QUALIFICA RLS": "RLS",
}
ALTRE = ("FORMAZIONE LAVORATORI ART. 37", "ABILITAZIONE LAVORI ELETTRICI", "ABILITAZIONE USO DPI ELETTRICI", "ABILITAZIONE DIISOCIANATI", "ATEX",
         "ABILITAZIONE GRU MOBILI CON BRACCIO TELESCOPICO", "ABILITAZIONE CARRELLI TELESCOPICI", "ABILITAZIONE PREPOSTO TRAFFICO VEICOLARE")
PERIODICITA = {"Annuale": 12, "Biennale": 24, "Triennale": 36, "Quinquennale": 60}
_cache = [0.0, None]


def _conn():
    if str(COMMESSE / "pipeline") not in sys.path:
        sys.path.append(str(COMMESSE / "pipeline"))
    import sorgente_sql
    cfg = dict(json.loads((COMMESSE / "config/soglie.json").read_text(encoding="utf-8"))["sql"])
    cfg.update(server=SERVER, database=DATABASE, utente="siciet_dashboard", keychain_servizio=PORTACHIAVI, password_env="QUARTAEVO_SQL_PASSWORD")
    return sorgente_sql.connetti(cfg)


def _d(x):
    return x.date() if x and x.year > 1900 else None


def _leggi():
    """-> {codice Quartaevo: dict(nome, qualifica, assunzione, visita, competenze)} dei dipendenti in forza. Cache di 10 minuti."""
    if _cache[1] is not None and time.time() - _cache[0] < 600:
        return _cache[1]
    c = _conn()
    try:
        cur = c.cursor()
        per, oggi = {}, date.today()
        for cod, cogn, nome, qual, ass, cess, est in cur.execute(
                "SELECT COD_RIFERIMENTO, RTRIM(TXT_SURNAME), RTRIM(TXT_NAME), RTRIM(UID_COMPANY_QUAL), DT_EMPLOYMENT, DT_TERMINATION, FLG_EXTERNAL "
                "FROM dbo.MYQBT_EMPLYE WHERE COD_RIFERIMENTO IS NOT NULL AND TEST_ = '0'").fetchall():
            if (_d(cess) and _d(cess) <= oggi) or str(est).strip() == "1":
                continue
            per[cod] = dict(cognome=cogn or "", nome=nome or "", qualifica=QUALIFICA.get((qual or "").strip(), ""), assunzione=_d(ass), visita=None, competenze=[])
        for cod, visita in cur.execute("SELECT h.KEY_EMPLOYEE, h.DT_HEALTH_GENERAL FROM dbo.MYQBT_HRDSSR h WHERE h.COD_RIFERIMENTO IS NOT NULL").fetchall():
            if cod in per:
                per[cod]["visita"] = _d(visita)
        for cod, desc, fatto, scade in cur.execute(
                "SELECT h.KEY_EMPLOYEE, RTRIM(k.DES_INSTANCE), s.DT_SKILL, s.DT_SKILL_DUE FROM dbo.MYQBT_HRDSSRDET_SKILL s "
                "JOIN dbo.MYQBT_HRDSSR h ON h.COD_AZIENDA = s.COD_AZIENDA AND h.COD_CICLO = s.COD_CICLO AND h.REV_CICLO = s.REV_CICLO AND h.COD_RIFERIMENTO = s.COD_RIFERIMENTO "
                "JOIN dbo.MYQBT_HRSKIL k ON k.COD_RIFERIMENTO = s.KEY_SKILL WHERE h.COD_RIFERIMENTO IS NOT NULL").fetchall():
            if cod in per and desc:
                per[cod]["competenze"].append((desc.strip(), _d(fatto), _d(scade)))
    finally:
        c.close()
    _cache[0], _cache[1] = time.time(), per
    return per


def stato(scadenza, oggi=None):
    oggi = oggi or date.today()
    if not scadenza:
        return ""
    return "scaduto" if scadenza < oggi else "in scadenza" if scadenza <= oggi + timedelta(days=CFG["preavviso_giorni"]) else "valido"


def aggiungi_mesi(d, mesi):
    m = d.month - 1 + mesi
    y, m = d.year + m // 12, m % 12 + 1
    ultimo = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, ultimo))


def sigle(competenze, oggi=None):
    """Sigle del POS dalle abilitazioni NON scadute, nell'ordine dei POS (DPI3 → (ia), (vr) o (vr+ia))."""
    oggi = oggi or date.today()
    valide = {SIGLE[d] for d, f, s in competenze if d in SIGLE and (s is None or s >= oggi)}
    out = []
    dpi = [x for x in ("vr", "ia") if f"DPI3({x})" in valide]
    if dpi:
        out.append("DPI3(" + "+".join(dpi) + ")")
    out += [sg for sg in ("PES", "PAV", "PEI", "PLE", "PR", "TV", "AC", "GRU", "CE") if sg in valide]
    return out


def scheda(p, periodicita="", oggi=None):
    """Riga dell'Allegato 2 per una persona di Quartaevo (visita e abilitazioni con stato)."""
    oggi = oggi or date.today()
    prossima = aggiungi_mesi(p["visita"], PERIODICITA[periodicita]) if p["visita"] and periodicita in PERIODICITA else None
    ruoli = {n: any(d == q and (s is None or s >= oggi) for d, f, s in p["competenze"])
             for n, q in (("preposto", "QUALIFICA PREPOSTO"), ("antincendio", "QUALIFICA ADDETTO ANTINCENDIO"), ("primo_soccorso", "QUALIFICA PRIMO SOCCORSO"))}
    scadute = [SIGLE.get(d, d) for d, f, s in p["competenze"] if (d in SIGLE or d in ALTRE) and s and s < oggi]
    return dict(nome=f'{p["cognome"]} {p["nome"]}'.strip(), qualifica=p["qualifica"], assunzione=p["assunzione"].isoformat() if p["assunzione"] else "",
                visita=p["visita"].isoformat() if p["visita"] else "", visita_prossima=prossima.isoformat() if prossima else "",
                visita_stato=stato(prossima, oggi) if prossima else "", sigle=sigle(p["competenze"], oggi), ruoli_proposti=ruoli, abilitazioni_scadute=sorted(set(scadute)))


def tutti():
    """Elenco leggero per la scelta dei lavoratori (nome, qualifica, assunzione)."""
    return sorted((dict(nome=f'{p["cognome"]} {p["nome"]}'.strip(), qualifica=p["qualifica"]) for p in _leggi().values()), key=lambda x: x["nome"])


def per_nome(nome):
    """Persona di Quartaevo con quel nome (abbinamento per parole); None se manca o è ambigua."""
    trovati = [p for p in _leggi().values() if stessa(nome, f'{p["cognome"]} {p["nome"]}')]
    return trovati[0] if len(trovati) == 1 else None
