"""Quale azienda si sta servendo (per richiesta o per estrazione). I dati di ICEM stanno a parte, in data/icem/."""
import threading
from contextlib import contextmanager

AZIENDE = {"siciet": dict(db="SICIET_M4", dms="SICIET_DMS_M4"), "icem": dict(db="ICEM_M4", dms="ICEM_DMS_M4")}
_qui = threading.local()


def corrente():
    return getattr(_qui, "azienda", "siciet")


@contextmanager
def per(azienda):
    if azienda not in AZIENDE:
        raise ValueError("azienda sconosciuta")
    prima, _qui.azienda = corrente(), azienda
    try:
        yield
    finally:
        _qui.azienda = prima


def percorso(p):
    """Il file di dati dell'azienda corrente: data/x -> data/icem/x per ICEM."""
    if corrente() == "siciet":
        return p
    (p.parent / corrente()).mkdir(parents=True, exist_ok=True)
    return p.parent / corrente() / p.name
