"""Regole del modulo LISL di Baker Hughes (Ver. 2.2020 Rev.4), ricavate dalle sue macro."""
import re

IMBALLI = ["BASE_THERMO", "REEL", "WOODEN_CRATE", "CONTAINER", "EPDM", "DRUM", "CAGE", "INTERCEPT",
           "STRAPS", "CARDBOARD_BOX", "PALLET", "BAG", "SADDLE", "SADDLE_THERMO", "UNPACKED",
           "TARPAULIN", "THERMOSHRINK", "SUITCASE"]
LIMITE = 32767          # la macro somma il codice a barre in un Integer: oltre va in overflow
MAX_CARATTERI = 40


def pulisci(testo, descrizione=False):
    """La stessa pulizia che fa la macro prima di generare le etichette."""
    t = str(testo or "").replace("\r", " ").replace("\n", " ").replace("\t", " ")
    for a, b in (("?", ""), ("%", ""), ("@", ""), ('"', "''"), ("Ø", "DIAM"), ("ø", "GRAD"), ("÷", "")):
        t = t.replace(a, b)
    if descrizione:
        for a, b in ((",", "."), ("«", "1/2"), ("¬", "1/4"), ("ó", "3/4")):
            t = t.replace(a, b)
    return re.sub(" {2,}", " ", t).strip()


def _b(c):
    return ord(c) - 32 if len(c) == 1 and 32 <= ord(c) < 127 else 0


def somma_etichette(s):
    """String128BC2: etichette."""
    i, j, c, in_b, n = 0, 0, 104, True, len(s)
    while i < n:
        cifre = i < n - 1 and s[i] in "0123456789" and s[i + 1] in "0123456789"
        if cifre == in_b:
            j += 1
            c += (99 if in_b else 100) * j
            in_b = not in_b
        j += 1
        if in_b:
            c += _b(s[i]) * j
            i += 1
        else:
            c += int(s[i:i + 2]) * j
            i += 2
    return c


def somma_ddt(s):
    """String128BC: allegato DDT. Posizioni fisse, legge al massimo 29 caratteri."""
    valori = [_b(s[i:i + 1]) for i in range(3)]
    coppia = lambda i: int(s[i:i + 2]) if re.fullmatch("[0-9]{2}", s[i:i + 2]) else 0
    valori += [99, coppia(3), coppia(5), coppia(7), 100]
    valori += [_b(s[i:i + 1]) for i in range(9, 14)]
    valori += [99, coppia(14), coppia(16), coppia(18), 100]
    valori += [_b(s[i:i + 1]) for i in range(20, 23)]
    valori += [_b(c) for c in s[23:29]]
    return 104 + sum(v * j for j, v in enumerate(valori, 1))


def disegno(testata, riga):
    if testata.get("senza_disegno"):
        return "-".join(str(testata.get(k, "")).strip() for k in ("ordine", "linea", "spedizione"))
    return pulisci(riga.get("disegno")).replace(" ", "")


def riferimento(testata, riga):
    return "_".join([pulisci(testata.get("item_code")), disegno(testata, riga), pulisci(riga.get("marca"))])


def _numero(v):
    return re.fullmatch(r"\d+([.,]\d+)?", str(v).strip()) is not None


def controlla(testata, righe):
    """Restituisce (righe calcolate, problemi). Un problema «blocco» impedisce di usare il LISL."""
    problemi, calcolate, visti = [], [], {}

    def segna(riga, testo, blocco=True):
        problemi.append({"riga": riga, "testo": testo, "blocco": blocco})

    for k, nome in (("item_code", "Item code"), ("item_desc", "Descrizione articolo"), ("ordine", "Ordine"),
                    ("linea", "Linea"), ("spedizione", "Numero spedizione"), ("job", "Job"),
                    ("destinazione", "Destinazione"), ("fornitore_nome", "Fornitore"),
                    ("fornitore_codice", "Codice fornitore NP")):
        if not str(testata.get(k, "")).strip():
            segna(0, f"Testata: manca «{nome}»")
    if not righe:
        segna(0, "Non ci sono righe")
    colli, ddt_tagliati = 0, 0
    for n, r in enumerate(righe, 1):
        rif = riferimento(testata, r)
        somma = max(somma_etichette(rif), somma_ddt(rif))
        calcolate.append({"riferimento": rif, "caratteri": len(rif), "somma": somma})
        for k, nome in (("marca", "marca"), ("descrizione", "descrizione"), ("qta", "quantità")):
            if not str(r.get(k, "")).strip():
                segna(n, f"manca la {nome}")
        if not testata.get("senza_disegno") and not str(r.get("disegno", "")).strip():
            segna(n, "manca il disegno di riferimento")
        if len(rif) > MAX_CARATTERI:
            segna(n, f"riferimento di {len(rif)} caratteri (massimo {MAX_CARATTERI})")
        if somma > LIMITE:
            segna(n, "il riferimento manda la macro in overflow: accorciare marca o disegno")
        if any(not 32 <= ord(c) < 127 for c in rif):
            segna(n, "il riferimento contiene caratteri che il codice a barre non accetta")
        if len(rif) > 29:
            ddt_tagliati += 1
        if rif in visti:
            segna(n, f"stesso riferimento della riga {visti[rif]}", False)
        visti.setdefault(rif, n)
        if str(r.get("qta", "")).strip() and not _numero(r["qta"]):
            segna(n, "quantità non numerica")
        imballo = str(r.get("imballo", "")).strip()
        misure = [str(r.get(k, "")).strip() for k in ("c_l", "c_p", "c_h", "lordo", "netto")]
        if imballo:
            colli += 1
            if imballo not in IMBALLI:
                segna(n, f"tipo di imballo non previsto: {imballo}")
            if not all(misure):
                segna(n, "collo senza tutte le misure e i pesi")
        elif any(misure):
            segna(n, "misure o pesi del collo senza tipo di imballo")
        elif colli == 0:
            segna(n, "la riga non è in nessun collo: il tipo di imballo va sulla prima riga")
        for k in ("l", "p", "h", "peso", "c_l", "c_p", "c_h", "lordo", "netto"):
            if str(r.get(k, "")).strip() and not _numero(r[k]):
                segna(n, "misure e pesi devono essere numeri")
                break
    if ddt_tagliati:
        segna(0, f"DDT Attachments: per {ddt_tagliati} righe il codice a barre legge solo i primi 29 caratteri "
                 "(difetto del modulo). Provare con un lettore prima di spedire.", False)
    return calcolate, problemi
