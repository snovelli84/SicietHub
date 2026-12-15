"""Mail all'ufficio acquisti con il dettaglio dell'ordine da emettere (una per subappaltatore)."""
import sys
from pathlib import Path

from . import db

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "design"))
import posta  # noqa: E402

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]


def nome_mese(m):
    return f"{MESI[int(m[5:7]) - 1]} {m[:4]}"


def euro(x):
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def ore_it(x):
    return f"{x:g}".replace(".", ",")


def testo(commessa, mese, f, varianti, chi, quando):
    righe = []
    for v in varianti:
        h = f["ore_varianti"].get(v["codice"], 0)
        if h:
            righe.append(f"  {v['codice']:<10} {(v['cliente'] or ''):<16} {ore_it(h):>8} h × {f['tariffa']:g} €/h = {euro(f['importi'][v['codice']]):>14}")
    nomi = [f"  {p['cognome']} {p['nome']}" + (f" ({p['qualifica'].lower()})" if p["qualifica"] else "") + f": {ore_it(p['totale'])} h" for p in f["persone"] if p["totale"]]
    oggetto = f"Ordine da emettere - {commessa} - {nome_mese(mese)} - {f['nome']}"
    corpo = (f"Buongiorno,\nper la commessa {commessa} sono state confermate le ore del mese di {nome_mese(mese)} del subappaltatore {f['nome']}"
             f"{' (P.IVA ' + f['piva'] + ')' if f['piva'] else ''}{', codice Mago ' + f['mago'] if f['mago'] else ''}.\n"
             f"Si chiede di emettere l'ordine di acquisto con questo dettaglio, una riga per ogni variante:\n\n"
             + "\n".join(righe) + f"\n\n  TOTALE      {ore_it(f['ore_totali'])} h = {euro(f['importo'])} (imponibile)\n\n"
             f"Personale impiegato:\n" + "\n".join(nomi) + f"\n\nOre confermate da {chi} il {quando[8:10]}/{quando[5:7]}/{quando[:4]} alle {quando[11:16]}.\n"
             f"Il dettaglio resta nella scheda «Ore subappaltatori» della commessa.\nCordiali saluti")
    return oggetto, corpo


def invia_o_registra(c, commessa, mese, f, varianti, chi, quando):
    oggetto, corpo = testo(commessa, mese, f, varianti, chi, quando)
    cfg = db.CFG
    if cfg.get("invio_mail"):
        a = cfg["acquisti"]
    else:
        a = cfg.get("destinatari_prova") or []
    esito = "non inviata (invio spento)"
    if a:
        ok, es = posta.invia(cfg["mittente_posta"], a, oggetto + ("" if cfg.get("invio_mail") else " [PROVA]"), corpo)
        esito = ("inviata a " + ", ".join(a) + ("" if cfg.get("invio_mail") else " (solo prova)")) if ok else f"non inviata: {es}"
    c.execute("INSERT INTO mail (quando, commessa, mese, fornitore_id, a, oggetto, corpo, esito) VALUES (?,?,?,?,?,?,?,?)",
              (db.ora(), commessa, mese, f["id"], ", ".join(cfg["acquisti"]), oggetto, corpo, esito))
    return esito
