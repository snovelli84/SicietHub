"""Scheda del dipendente: anagrafica e rapporto da Quartaevo (sola lettura) + ferie e permessi dai prospetti del consulente.
Niente retribuzione, niente dati sanitari/familiari. Ogni apertura va nel registro."""
import json
from datetime import date, datetime

import archivio as A
import documenti as DOC
import ferie as FER
import incrocio as I
import profilo as PRO
import sicurezza as SIC

LOG = A.DATI / "log_scheda.jsonl"
CONTRATTO = {"EMPCNT1": "Indeterminato a tempo pieno", "EMPCNT2": "Determinato a tempo pieno",
             "EMPCNT3": "Indeterminato a tempo parziale", "CONTRC0001": "Apprendista", "CONTRC0007": "Operaio"}
DURATA = {"CTRDRT0001": "Tempo determinato", "CTRDRT0002": "Tempo indeterminato"}
QUALIFICA = {"EMPQUL0001": "Operaio", "EMPQUL0002": "Impiegato", "EMPQULA": "Dipendente", "EMPQULI": "Apprendista"}
STUDIO = {"SCHLEV0001": "Nessuno", "SCHLEV0003": "Media inferiore", "SCHLEV0005": "Diploma", "SCHLEV0007": "Laurea"}
COLONNE = ("TXT_SURNAME, TXT_NAME, DT_BIRTH, TXT_BIRTH_PLACE, TXT_BIRTH_PROVINCE, TXT_VAT, TXT_ADDRESS, TXT_STREET_NUM, "
           "TXT_TOWN, TXT_ZIP, TXT_PROVINCE, TXT_MOBILE_PHONE, TXT_EMAIL, UID_SCHOL_LEVEL, UID_CONTRACT, UID_CON_DURATION, "
           "UID_COMPANY_QUAL, DT_EMPLOYMENT, DT_CONTRACT_END, DT_TERMINATION, FLG_TRIAL_PERIOD, DT_TRIAL_PERIOD, FLG_EXTERNAL")


def _t(x):
    return (x or "").strip() if isinstance(x, str) else ""


def _d(x):
    s = x.strftime("%Y-%m-%d") if x else ""
    return s if s > "1900-01-01" else ""


def _riga(r):
    k = [c.strip() for c in COLONNE.split(",")]
    v = dict(zip(k, r))
    cf = _t(v["TXT_VAT"])
    via = " ".join(x for x in (_t(v["TXT_ADDRESS"]), _t(v["TXT_STREET_NUM"])) if x)
    luogo = " ".join(x for x in (_t(v["TXT_ZIP"]), _t(v["TXT_TOWN"]), f'({_t(v["TXT_PROVINCE"])})' if _t(v["TXT_PROVINCE"]) else "") if x)
    nato = _t(v["TXT_BIRTH_PLACE"]) + (f' ({_t(v["TXT_BIRTH_PROVINCE"])})' if _t(v["TXT_BIRTH_PROVINCE"]) else "")
    cod = lambda m, c: m.get(_t(v[c]), _t(v[c]))
    return dict(
        nome=f'{_t(v["TXT_SURNAME"])} {_t(v["TXT_NAME"])}'.strip(),
        anagrafica=dict(nascita=_d(v["DT_BIRTH"]), luogo_nascita=nato, codice_fiscale=cf if len(cf) == 16 else "",
                        indirizzo=via, localita=luogo, cellulare=_t(v["TXT_MOBILE_PHONE"]), email=_t(v["TXT_EMAIL"]),
                        titolo_studio=cod(STUDIO, "UID_SCHOL_LEVEL")),
        rapporto=dict(assunzione=_d(v["DT_EMPLOYMENT"]), contratto=cod(CONTRATTO, "UID_CONTRACT"), durata=cod(DURATA, "UID_CON_DURATION"),
                      qualifica=cod(QUALIFICA, "UID_COMPANY_QUAL"), scadenza_contratto=_d(v["DT_CONTRACT_END"]),
                      cessazione=_d(v["DT_TERMINATION"]), prova=("sì, fino al " + _d(v["DT_TRIAL_PERIOD"])) if str(v["FLG_TRIAL_PERIOD"]).strip() == "1" else "",
                      esterno=str(v["FLG_EXTERNAL"]).strip() == "1"))


def _quartaevo(nome):
    c = DOC._conn()
    try:
        righe = c.cursor().execute(f"SELECT {COLONNE} FROM dbo.MYQBT_EMPLYE WHERE COD_RIFERIMENTO IS NOT NULL AND TEST_ = '0'").fetchall()
    finally:
        c.close()
    schede = {f"{_t(r[0])} {_t(r[1])}": r for r in righe}
    trovati = I.abbina(dict(cognome=nome, nome=""), {k: k for k in schede})
    return _riga(schede[trovati[0]]) if len(trovati) == 1 else None


def _ferie(nome):
    out = []
    for p in sorted(FER.periodi()):
        d = FER.carica(p)
        chiavi = I.abbina(dict(cognome=nome, nome=""), {k: k for k in d["persone"]})
        if len(chiavi) == 1:
            x = d["persone"][chiavi[0]]
            out.append(dict(periodo=p, stato=x.get("stato", ""), voci=x.get("voci", {})))
    return out


def scheda(nome, chi, da, riga=None):
    q = None
    try:
        q = _quartaevo(nome)
    except Exception as e:                                       # noqa: BLE001
        print("ERRORE scheda/Quartaevo", type(e).__name__, e)
    fe = _ferie(nome)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(dict(quando=datetime.now().isoformat(timespec="seconds"), chi=chi, da=da, persona=nome), ensure_ascii=False) + "\n")
    cf = ((q or {}).get("anagrafica") or {}).get("codice_fiscale", "")
    pr = PRO.profilo(nome, riga, cf)
    try:
        sic = SIC.persona(nome, pr["campi"]["visita_periodicita"]["valore"])
    except Exception as e:                                       # noqa: BLE001
        print("ERRORE scheda/sicurezza", type(e).__name__, e)
        sic = None
    return dict(nome=nome, quartaevo=q, ferie=fe, profilo=pr, sicurezza=sic, oggi=date.today().isoformat())
