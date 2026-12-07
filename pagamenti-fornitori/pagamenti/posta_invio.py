"""Spedizione delle mail registrate da decisioni.py, tramite il modulo comune design/posta.py.

- Parte solo se autorizzazioni.invio_mail è true E design/posta.json ha invio_attivo true.
- Spedisce solo le mail registrate DOPO l'accensione (esito «in attesa di invio»): quelle di prova non partono mai.
- «<Responsabile> (indirizzo da AD)» diventa l'indirizzo vero cercandolo nel dominio (sola lettura); se non si trova,
  la mail resta nel registro con l'esito «indirizzo non trovato»."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

from pagamenti import decisioni

SICIET = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SICIET / "design"))
import posta  # noqa: E402

SUFFISSO = " (indirizzo da AD)"
_CACHE = {}


def indirizzo_da_ad(nome):
    """«MOTTOLA ALDO» -> mail dell'utenza attiva con le stesse parole nel nome, solo se unica."""
    if not _CACHE:
        sys.path.insert(0, str(SICIET / "hub-interno"))
        import dominio
        for v in dominio.cerca(f"(&{dominio.ATTIVI}(mail=*))", "givenName", "sn", "mail"):
            _CACHE.setdefault(dominio.chiave(dominio.nome_di(v)), set()).add(v["mail"][0].lower())
        _CACHE["_"] = set()
    import dominio
    trovati = _CACHE.get(dominio.chiave(nome), set())
    return next(iter(trovati)) if len(trovati) == 1 else None


def spedisci(conf=None, risolvi=indirizzo_da_ad, invia=posta.invia, adesso=None):
    conf = conf or posta.carica()
    if not (decisioni.A.get("invio_mail") and conf.get("invio_attivo")):
        return 0
    adesso = adesso or datetime.now()
    limite = (adesso - timedelta(days=2)).isoformat(timespec="seconds")
    inviate = 0
    with decisioni.BLOCCO, decisioni._conn() as c:
        for r in c.execute("SELECT * FROM mail WHERE inviata = 0 AND quando >= ? AND "
                           "(esito_invio = 'in attesa di invio' OR esito_invio LIKE 'errore di invio%') ORDER BY id", (limite,)).fetchall():
            dest = r["destinatario"]
            if dest.endswith(SUFFISSO):
                try:
                    dest = risolvi(dest[:-len(SUFFISSO)])
                except Exception as e:                      # dominio non raggiungibile: si riprova al giro dopo
                    c.execute("UPDATE mail SET esito_invio = ? WHERE id = ?", (f"errore di invio: dominio {type(e).__name__}", r["id"]))
                    continue
                if not dest:
                    c.execute("UPDATE mail SET esito_invio = 'indirizzo non trovato' WHERE id = ?", (r["id"],))
                    continue
            ok, esito = invia("pagamenti", [dest], r["oggetto"], r["corpo"], conf)
            c.execute("UPDATE mail SET inviata = ?, esito_invio = ?, destinatario = ? WHERE id = ?",
                      (1 if ok else 0, esito, dest if ok else r["destinatario"], r["id"]))
            inviate += ok
    return inviate
