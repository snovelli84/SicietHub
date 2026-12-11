"""Mail di apertura commessa/variante, come nel sistema vecchio (SharePoint):
- al capo commessa: «Nuova commessa», con il collegamento per assegnare il team;
- a commesse@siciet.it: comunicazione di apertura (codice, cliente, descrizione, capo, cartella) con il verbale PDF.
Parte da posta.py: con invio_attivo=false non spedisce nulla (e se c'è destinatario_prova va tutto a quella persona).
Un problema qui non blocca mai l'esito dello script."""
import html as _h
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "design"))
import posta  # noqa: E402

COMUNICAZIONE = "commesse@siciet.it"                    # sicurezza, ambiente, personale… (la lista in Exchange scarta i mittenti del relay)
URL_PORTALE = "https://hub.siciet.it:8448/"
VARIANTE = re.compile(r"(S\d{4})[A-Z]{1,4}\d{1,3}")


def cartella_utente(testo_esito):
    """«Creata: D:\\Siciet\\SICIET Commesse\\2058 …» -> «K:\\SICIET Commesse\\2058 …» (come la vedono le persone)."""
    t = re.sub(r"^\s*Creata:\s*", "", testo_esito or "")
    return re.sub(r"^.*?SICIET Commesse( TEST)?\\", "K:\\\\SICIET Commesse\\\\", t)


def _membri():
    """I membri della lista commesse@ (posta.local.json, chiave apertura_comunicazione), uno per uno: la lista in Exchange
    accetta solo mittenti interni autenticati e il relay del Mac mini non lo è. Senza elenco, la lista stessa."""
    return list(posta.carica().get("apertura_comunicazione") or [COMUNICAZIONE])


def _riga(k, v):
    return f"<tr><td style='padding:2px 12px 2px 0;color:#555'>{k}</td><td>{v}</td></tr>"


def componi(codice, dati, testo_esito, madre=None, verbale=None):
    """-> [(destinatari, oggetto, testo, html, allegati)] senza risolvere gli indirizzi: i destinatari sono
    nomi di persona (capo) o indirizzi (COMUNICAZIONE)."""
    e = _h.escape
    cart = cartella_utente(testo_esito)
    nome = f"{codice} {dati.get('cliente', '')} {dati.get('breve', '')}".strip()
    capo = (madre or dati).get("capo", "")
    allegati = [(f"Verbale apertura commessa {codice}.pdf", verbale, "application/pdf")] if verbale else []
    tab = ("<table style='border-collapse:collapse'>" + _riga("Codice", f"<b>{e(codice)}</b>")
           + _riga("Cliente", e(dati.get("cliente", ""))) + _riga("Descrizione", e(dati.get("lavoro", "")))
           + _riga("Capo commessa", e(capo)) + _riga("Cartella", f"<code>{e(cart)}</code>") + "</table>")
    nota = "<p>In allegato il verbale di apertura; è anche nella cartella <code>01_Amm</code>.</p>" if verbale else ""
    var = VARIANTE.fullmatch(codice)
    cosa = "sottocommessa" if var else "commessa"
    link = (f"<p><a href='{URL_PORTALE}' style='display:inline-block;padding:8px 16px;background:#0F5BB5;color:#fff;"
            "text-decoration:none;border-radius:4px'>Apri SICIET Commesse e assegna il team</a></p>")
    per_capo = (f"<p>È stata aperta la {cosa} <b>{e(nome)}</b>"
                + (f" nella commessa <b>{e(var[1])}</b>" if var else " e tu sei il capo commessa") + ".</p>"
                + f"<p>Cartella: <code>{e(cart)}</code></p>" + link
                + "<p>Nella scheda indica chi lavora sulla commessa (modifica o sola lettura) e chi ha l'accesso economico. "
                  "Per vedere la cartella sul server <b>oggi</b>, disconnettiti da Windows e accedi di nuovo (o riavvia il PC).</p>")
    per_com = f"<p>È stata aperta una nuova {cosa}.</p>" + tab + nota
    semplice = lambda h: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()
    return [
        ([capo] if capo else [], f"{'Nuova sottocommessa' if var else 'Nuova commessa'}: {nome}", semplice(per_capo), per_capo, []),
        (_membri(), f"Apertura {cosa} {codice} - {dati.get('cliente', '')} {dati.get('breve', '')}".strip(),
         semplice(per_com), per_com, allegati),
    ]


def invia_tutte(codice, dati, testo_esito, risolvi, madre=None, verbale=None, conf=None, invia=posta.invia):
    """Spedisce le due mail. risolvi(nome) -> indirizzo o None. Ritorna una riga di riepilogo per il registro."""
    esiti = []
    for dest, oggetto, testo, html, allegati in componi(codice, dati, testo_esito, madre, verbale):
        indirizzi = []
        for d in dest:
            a = d if "@" in d else risolvi(d)
            if a:
                indirizzi.append(a)
            else:
                esiti.append(f"{d}: indirizzo non trovato")
        if indirizzi:
            ok, es = invia("commesse", indirizzi, oggetto, testo, conf=conf, html=html, allegati=allegati)
            esiti.append(f"{', '.join(indirizzi)}: {es}")
    return "; ".join(esiti) or "nessuna mail"


# ---------- le altre tre mail del sistema vecchio ----------
IT = ["simone.novelli@siciet.it"]                      # chi riceve gli errori (come ITNotify)


def _semplice(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()


def mail_accesso(codice, dati, membro, testo_esito):
    """«Accesso a …» a chi viene aggiunto al team. membro = {p: nome, a: RW|R, eco: bool}."""
    e = _h.escape
    nome = f"{codice} {dati.get('cliente', '')} {dati.get('breve', '')}".strip()
    livello = "modifica" if membro.get("a") == "RW" else "sola lettura"
    eco = " e <b>accesso ai dati economici</b>" if membro.get("eco") else ""
    h = (f"<p>Sei stato aggiunto a <b>{e(nome)}</b> con accesso in <b>{livello}</b>{eco}.</p>"
         f"<p>Cartella: <code>{e(cartella_utente(testo_esito))}</code></p>"
         "<p>Se non vedi ancora la cartella, disconnettiti da Windows e accedi di nuovo.</p>")
    return [membro["p"]], f"Accesso a {nome}", _semplice(h), h, []


def mail_cloud(codice, dati, persona, cartelle, link):
    """«Accesso da fuori a …» a chi viene abilitato alla copia su SharePoint. persona = {email, nome, carica}."""
    e = _h.escape
    nome = f"{codice} {dati.get('cliente', '')} {dati.get('breve', '')}".strip()
    carica = ("<p>Puoi caricare foto e documenti nella sottocartella <b>Da_Cantiere</b> dentro ciascuna cartella: arrivano da soli sul server, nella stessa cartella "
              "(non sostituiscono mai file più recenti).</p>") if persona.get("carica") else ""
    h = (f"<p>Sei stato abilitato a consultare da fuori la commessa <b>{e(nome)}</b>, su SharePoint, in <b>sola lettura</b>.</p>"
         f"<p>Cartelle: <b>{e(', '.join(cartelle))}</b><br>Apri: <a href=\"{e(link)}\">{e(link)}</a></p>{carica}"
         "<p>Accedi con il tuo account aziendale Microsoft; funziona anche da telefono, senza VPN. "
         "I file vengono aggiornati sul cloud circa ogni mezz'ora.</p>")
    return [persona["email"]], f"Accesso da fuori a {nome}", _semplice(h), h, []


def mail_errore(codice, testo):
    h = (f"<p>La commessa <b>{_h.escape(codice)}</b> non è stata creata sul file server.</p>"
         f"<p>{_h.escape(testo)}</p><p>Lo script riprova da solo; se serve, dettagli nel log sul file server.</p>")
    return IT, f"Commesse: errore su {codice}", _semplice(h), h, []


def mail_revisione(codice, dati, rev, verbale=None):
    e = _h.escape
    nome = f"{codice} {dati.get('cliente', '')} {dati.get('breve', '')}".strip()
    h = (f"<p>È stata emessa la <b>revisione {rev}</b> del verbale di apertura della commessa <b>{e(nome)}</b>.</p>"
         "<p>Il PDF è anche nella cartella <code>01_Amm</code>.</p>")
    all_ = [(f"Verbale apertura commessa {codice} Rev {rev}.pdf", verbale, "application/pdf")] if verbale else []
    return _membri(), f"Verbale apertura commessa {codice} - Rev {rev}", _semplice(h), h, all_


def spedisci(mail, risolvi, conf=None, invia=posta.invia):
    """mail = (destinatari, oggetto, testo, html, allegati) come da componi(). Riepilogo per il registro."""
    dest, oggetto, testo, html, allegati = mail
    indirizzi, esiti = [], []
    for d in dest:
        a = d if "@" in d else risolvi(d)
        if a:
            indirizzi.append(a)
        else:
            esiti.append(f"{d}: indirizzo non trovato")
    if indirizzi:
        ok, es = invia("commesse", indirizzi, oggetto, testo, conf=conf, html=html, allegati=allegati)
        esiti.append(f"{', '.join(indirizzi)}: {es}")
    return "; ".join(esiti) or "nessuna mail"
