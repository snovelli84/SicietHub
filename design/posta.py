"""Invio posta comune ai servizi SICIET (sul Mac mini, nessuna password).

- Un mittente diverso per servizio (design/posta.json), con nome visibile e prefisso nell'oggetto.
- Parte SPENTO: con invio_attivo=false (o relay vuoto) non spedisce nulla e dice perche'.
- Destinatari solo del dominio ammesso e mai da testo libero dell'utente (li sceglie il chiamante dal codice).
- Il chiamante registra l'esito nel proprio registro."""
import json
import re
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path

CONFIG = Path(__file__).with_name("posta.json")
INDIRIZZO = re.compile(r"^[A-Za-z0-9._%+'-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})$")


def carica(percorso=CONFIG):
    """posta.json (versionato, senza dati personali) + posta.local.json (NON versionato: destinatario_prova, ecc.)."""
    conf = json.loads(Path(percorso).read_text(encoding="utf-8"))
    locale = Path(percorso).with_name("posta.local.json")
    if locale.exists():
        conf.update(json.loads(locale.read_text(encoding="utf-8")))
    return conf


def indirizzi_validi(destinatari, conf):
    """Restituisce la lista pulita o solleva ValueError (niente invii a domini esterni o con a-capo)."""
    out = []
    for d in destinatari:
        d = (d or "").strip()
        m = INDIRIZZO.match(d)
        if not m or m.group(1).lower() not in conf["domini_ammessi"]:
            raise ValueError(f"destinatario non ammesso: {d[:60]!r}")
        out.append(d)
    if not out:
        raise ValueError("nessun destinatario")
    return out


def costruisci(servizio, destinatari, oggetto, corpo, conf, rispondi_a=None, html=None, allegati=()):
    m = conf["mittenti"][servizio]
    msg = EmailMessage()
    msg["From"] = formataddr((m["nome"], m["da"]))
    veri = indirizzi_validi(destinatari, conf)
    prova = (conf.get("destinatario_prova") or "").strip()
    if prova:                                   # collaudo: tutto a una sola persona, il destinatario vero resta nell'oggetto
        msg["To"] = indirizzi_validi([prova], conf)[0]
        msg["X-SICIET-Destinatari-Veri"] = ", ".join(veri)
    else:
        msg["To"] = ", ".join(veri)
    if rispondi_a:
        msg["Reply-To"] = indirizzi_validi([rispondi_a], conf)[0]
    ogg = f"{oggetto} (PROVA, per: {', '.join(veri)})" if prova else oggetto
    msg["Subject"] = " ".join(f"{m['prefisso']} {ogg}".split())[:240]
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=m["da"].split("@")[1])
    msg["X-SICIET-Servizio"] = servizio
    msg.set_content(corpo)
    if html:
        msg.add_alternative(html, subtype="html")
    for nome, dati, tipo in allegati:           # (nome file, byte, «application/pdf»)
        principale, _, sotto = tipo.partition("/")
        msg.add_attachment(dati, maintype=principale, subtype=sotto or "octet-stream", filename=nome)
    return msg


def invia(servizio, destinatari, oggetto, corpo, conf=None, rispondi_a=None, trasporto=smtplib.SMTP, html=None, allegati=()):
    """Ritorna (inviata: bool, esito: str). Non solleva per problemi di rete: l'esito va nel registro."""
    conf = conf or carica()
    try:
        msg = costruisci(servizio, destinatari, oggetto, corpo, conf, rispondi_a, html, allegati)
    except (ValueError, KeyError) as e:
        return False, f"rifiutata: {e}"
    if not conf.get("invio_attivo"):
        return False, "modalità prova: invio spento"
    r = conf.get("relay", {})
    if not r.get("host"):
        return False, "relay non configurato"
    try:
        with trasporto(r["host"], int(r.get("porta", 25)), timeout=20) as s:
            if r.get("starttls", True):
                s.starttls()
            s.send_message(msg)
        return True, "inviata"
    except Exception as e:  # rete, relay che rifiuta, ecc.
        return False, f"errore di invio: {type(e).__name__}: {str(e)[:150]}"
