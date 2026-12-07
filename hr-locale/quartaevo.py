"""Quartaevo (sistema sicurezza e formazione) in SOLA LETTURA: solo nome, assunzione, cessazione.
Il permesso SQL è limitato per colonna (icem/quartaevo-utente-sola-lettura.sql); password nel Portachiavi."""
import json
import sys
from datetime import date
from pathlib import Path

COMMESSE = Path(__file__).resolve().parent.parent / "dashboard-commesse"
SERVER, DATABASE, PORTACHIAVI = "192.168.1.156,1433", "Q3", "quartaevo-sql"


def _d(x):
    s = x.strftime("%Y-%m-%d") if x else ""
    return s if s > "1900-01-01" else ""


def dipendenti():
    """-> [dict(cognome, nome, assunto, contratto_fino, cessato, esterno)]"""
    if str(COMMESSE / "pipeline") not in sys.path:
        sys.path.append(str(COMMESSE / "pipeline"))
    import sorgente_sql
    cfg = dict(json.loads((COMMESSE / "config/soglie.json").read_text(encoding="utf-8"))["sql"])
    locale = COMMESSE / "config/sql.json"
    if locale.exists():
        cfg.update(json.loads(locale.read_text(encoding="utf-8")))
    cfg.update(server=SERVER, database=DATABASE, utente="siciet_dashboard", keychain_servizio=PORTACHIAVI,
               password_env="QUARTAEVO_SQL_PASSWORD")
    conn = sorgente_sql.connetti(cfg)
    try:
        righe = conn.cursor().execute(
            "SELECT TXT_SURNAME, TXT_NAME, DT_EMPLOYMENT, DT_CONTRACT_END, DT_TERMINATION, FLG_EXTERNAL "
            "FROM dbo.MYQBT_EMPLYE WHERE COD_RIFERIMENTO IS NOT NULL AND TEST_ = '0'").fetchall()
    finally:
        conn.close()
    return [dict(cognome=(r[0] or "").strip(), nome=(r[1] or "").strip(), assunto=_d(r[2]), contratto_fino=_d(r[3]),
                 cessato=_d(r[4]), esterno=str(r[5]).strip() == "1") for r in righe]


def in_forza(persone, oggi=None):
    oggi = oggi or date.today().isoformat()
    return [p for p in persone if not (p["cessato"] and p["cessato"] <= oggi)]
