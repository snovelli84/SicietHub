"""Anagrafica clienti di Mago (SOLA LETTURA) per compilare committente e impresa appaltatrice."""
import json
import sys
from pathlib import Path

COMMESSE = Path(__file__).resolve().parent.parent.parent / "dashboard-commesse"
TIPO_CLIENTE = 3211264


def _conn():
    if str(COMMESSE / "pipeline") not in sys.path:
        sys.path.append(str(COMMESSE / "pipeline"))
    import sorgente_sql
    cfg = dict(json.loads((COMMESSE / "config/soglie.json").read_text(encoding="utf-8"))["sql"])
    loc = COMMESSE / "config/sql.json"
    if loc.exists():
        cfg.update(json.loads(loc.read_text(encoding="utf-8")))
    return sorgente_sql.connetti(cfg)


def _t(x):
    return " ".join(str(x or "").split())


def _riga(r):
    nome, ind, cap, citta, prov, tel, piva, cf = (_t(x) for x in r)
    luogo = " ".join(x for x in (cap, citta, f"({prov})" if prov else "") if x)
    return dict(nome=nome, indirizzo=", ".join(x for x in (ind, luogo) if x), tel=tel, cf=piva or cf)


def cerca(testo, limite=15):
    """Clienti il cui nome contiene il testo (almeno 3 caratteri)."""
    testo = _t(testo)
    if len(testo) < 3:
        return []
    c = _conn()
    try:
        cur = c.cursor()
        cur.execute("SELECT TOP (?) CompanyName, Address, ZIPCode, City, County, Telephone1, TaxIdNumber, FiscalCode FROM MA_CustSupp "
                    "WHERE CustSuppType = ? AND Disabled = '0' AND CompanyName LIKE ? ORDER BY CompanyName", limite, TIPO_CLIENTE, f"%{testo}%")
        return [_riga(r) for r in cur.fetchall()]
    finally:
        c.close()


def unico(nome):
    """Il cliente di Mago con quel nome, solo se ce n'è uno (per precompilare senza indovinare)."""
    try:
        r = cerca(nome, 3)
    except Exception:                                    # noqa: BLE001
        return None
    return r[0] if len(r) == 1 else None
